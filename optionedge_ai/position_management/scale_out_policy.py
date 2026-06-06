from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .models import ExitAction, ExitTriggerType, ManagedPosition
from optionedge_ai.contracts.models import SCHEMA_VERSION


@dataclass(frozen=True)
class ScaleOutStage:
    name: str
    exit_percent: float
    trigger_type: str
    trigger_value: Any = None
    move_remaining_sl_to: Optional[str] = None
    trail_remaining: bool = False
    min_open_percent: float = 0.0
    priority: str = "NORMAL"
    metadata: Dict[str, Any] = field(default_factory=dict)


class ScaleOutPolicyEngine:
    """Config-driven partial-profit booking policy.

    The engine does not assume fixed targets.  It supports R-multiple, absolute
    profit, premium gain percentage, chart-level, risk, and time-based triggers.
    """

    DEFAULT_STAGES = [
        ScaleOutStage("TP1", 50.0, ExitTriggerType.RR_MULTIPLE.value, 1.0, "BREAKEVEN", True, 50.0, "HIGH"),
        ScaleOutStage("TP2", 25.0, ExitTriggerType.RR_MULTIPLE.value, 1.8, None, True, 25.0, "NORMAL"),
        ScaleOutStage("FINAL_EXIT", 25.0, "CHART_TARGET_OR_TRAILING_STOP", None, None, True, 0.0, "NORMAL"),
    ]

    def __init__(self, settings: Any):
        self.settings = settings
        self.enabled = bool(settings.get("partial_exit.enabled", True)) if settings else True
        self.stages = self._load_stages(settings)

    def _load_stages(self, settings: Any) -> List[ScaleOutStage]:
        raw = settings.get("partial_exit.stages", None) if settings else None
        if not raw:
            return list(self.DEFAULT_STAGES)
        stages: List[ScaleOutStage] = []
        for row in raw:
            stages.append(ScaleOutStage(
                name=str(row.get("name", f"STAGE_{len(stages)+1}")),
                exit_percent=float(row.get("exit_percent", 0.0)),
                trigger_type=str(row.get("trigger_type", "RR_MULTIPLE")),
                trigger_value=row.get("trigger_value"),
                move_remaining_sl_to=row.get("move_remaining_sl_to"),
                trail_remaining=bool(row.get("trail_remaining", False)),
                min_open_percent=float(row.get("min_open_percent", 0.0)),
                priority=str(row.get("priority", "NORMAL")),
                metadata=dict(row.get("metadata", {}) or {}),
            ))
        return [s for s in stages if s.exit_percent > 0]

    def evaluate(self, position: ManagedPosition, context: Dict[str, Any]) -> List[ExitAction]:
        if not self.enabled or position.open_quantity <= 0:
            return []
        actions: List[ExitAction] = []
        for stage in self.stages:
            if stage.name in position.scale_out_completed:
                continue
            if position.open_ratio * 100 < stage.min_open_percent:
                continue
            passed, reason = self._trigger_met(stage, position, context)
            if not passed:
                continue
            qty = self._round_exit_quantity(position, stage.exit_percent)
            if qty <= 0:
                continue
            actions.append(ExitAction(
                action_id=f"EXIT-{position.trade_id}-{stage.name}",
                trade_id=position.trade_id,
                decision_id=position.decision_id,
                instrument=position.instrument,
                stage_name=stage.name,
                trigger_type=stage.trigger_type,
                exit_percent=stage.exit_percent,
                exit_quantity=qty,
                reason=reason,
                priority=stage.priority,
                move_remaining_sl_to=stage.move_remaining_sl_to,
                activate_trailing=stage.trail_remaining,
                metadata={"stage": stage.__dict__, "context": {k: context.get(k) for k in sorted(context.keys()) if k in {"rr_multiple", "premium_gain_pct", "chart_target_hit", "smc_conflict", "time_exit_required"}}},
            ))
        return actions

    def _trigger_met(self, stage: ScaleOutStage, p: ManagedPosition, ctx: Dict[str, Any]) -> tuple[bool, str]:
        t = stage.trigger_type.upper()
        value = stage.trigger_value
        rr = float(ctx.get("rr_multiple", 0.0))
        premium_gain = float(ctx.get("premium_gain_pct", 0.0))
        pnl = float(ctx.get("net_pnl", p.net_pnl))
        if t == ExitTriggerType.RR_MULTIPLE.value:
            return rr >= float(value or 0.0), f"RR multiple {rr:.2f} reached threshold {value}"
        if t == ExitTriggerType.ABSOLUTE_PNL.value:
            return pnl >= float(value or 0.0), f"Net P&L {pnl:.2f} reached threshold {value}"
        if t == ExitTriggerType.PREMIUM_GAIN_PCT.value:
            return premium_gain >= float(value or 0.0), f"Premium gain {premium_gain:.2f}% reached threshold {value}%"
        if t in {"CHART_TARGET_OR_TRAILING_STOP", ExitTriggerType.CHART_TARGET.value}:
            return bool(ctx.get("chart_target_hit") or ctx.get("trailing_stop_hit")), "Chart target or trailing stop condition active"
        if t == ExitTriggerType.CHART_INVALIDATION.value:
            return bool(ctx.get("chart_invalidation_hit")), "Chart invalidation level breached"
        if t == ExitTriggerType.SMC_CONFLICT.value:
            return bool(ctx.get("smc_conflict")), "Smart-money conflict appeared against open position"
        if t == ExitTriggerType.MTF_ALIGNMENT_BREAK.value:
            return bool(ctx.get("mtf_alignment_break")), "MTF alignment broke against position"
        if t == ExitTriggerType.VWAP_LOSS.value:
            return bool(ctx.get("vwap_loss")), "VWAP state lost against position"
        if t == ExitTriggerType.TIME_EXIT.value:
            return bool(ctx.get("time_exit_required")), "Configured time exit condition active"
        if t == ExitTriggerType.EXPIRY_RISK_REDUCTION.value:
            return bool(ctx.get("expiry_risk_reduction")), "Expiry risk reduction condition active"
        return False, f"Trigger {t} not active"

    def _round_exit_quantity(self, p: ManagedPosition, percent: float) -> int:
        target = int(round(p.open_quantity * float(percent) / 100.0))
        lot_size = int(p.metadata.get("lot_size") or 1)
        if lot_size > 1:
            target = (target // lot_size) * lot_size
        if target <= 0 and p.open_quantity > 0:
            target = min(p.open_quantity, lot_size)
        return max(0, min(p.open_quantity, target))
