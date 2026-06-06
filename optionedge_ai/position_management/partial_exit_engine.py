from __future__ import annotations
from datetime import datetime, time
from typing import Any, Dict, Iterable, List

from optionedge_ai.contracts.models import SCHEMA_VERSION
from .models import ManagedPosition, PartialExitDecision, ExitAction, ExitTriggerType
from .scale_out_policy import ScaleOutPolicyEngine
from .breakeven_stop_manager import BreakevenStopManager
from .trailing_stop_manager import TrailingStopManager


class PartialExitEngine:
    """Multi-condition partial exit engine.

    Works in PAPER, SHADOW, RESTRICTED and LIVE with the same decision logic.  It
    produces exit actions only; actual order routing is handled by ExitOrderRouter.
    """

    def __init__(self, settings: Any):
        self.settings = settings
        self.enabled = bool(settings.get("partial_exit.enabled", True)) if settings else True
        self.policy = ScaleOutPolicyEngine(settings)
        self.be = BreakevenStopManager(settings)
        self.trailing = TrailingStopManager(settings)
        self.no_new_exit_after = str(settings.get("partial_exit.no_partial_exit_after", "15:20")) if settings else "15:20"

    def evaluate(self, position: ManagedPosition, market_context: Dict[str, Any] | None = None) -> PartialExitDecision:
        now = datetime.now()
        ctx = self._build_context(position, market_context or {}, now)
        if not self.enabled:
            return PartialExitDecision(SCHEMA_VERSION, now.isoformat(), position.trade_id, position.decision_id, position.instrument, "DISABLED", [], ["partial_exit.disabled"], ctx)
        if position.open_quantity <= 0:
            return PartialExitDecision(SCHEMA_VERSION, now.isoformat(), position.trade_id, position.decision_id, position.instrument, "NO_OPEN_QTY", [], ["Position has no open quantity"], ctx)
        actions = self._hard_protection_actions(position, ctx)
        if not actions:
            actions = self.policy.evaluate(position, ctx)
        for a in actions:
            if a.move_remaining_sl_to == "BREAKEVEN":
                ctx.setdefault("breakeven_updates", []).append(self.be.apply(position, a))
            if a.activate_trailing:
                ctx.setdefault("trailing_updates", []).append(self.trailing.update(position, ctx.get("current_price"), ctx))
        status = "EXIT_ACTIONS" if actions else "HOLD"
        return PartialExitDecision(SCHEMA_VERSION, now.isoformat(), position.trade_id, position.decision_id, position.instrument, status, actions, [], ctx)


    def _hard_protection_actions(self, position: ManagedPosition, ctx: Dict[str, Any]) -> List[ExitAction]:
        """Institutional fail-fast exit protection for damaged option spreads.

        Scale-out policy is profit/management oriented.  This guard is loss
        prevention: when spread value collapses, P&L reliability is unsafe,
        quote/liquidity truth deteriorates, or expiry theta risk becomes active,
        it returns a full-position exit action before normal HOLD logic can keep
        the trade alive.
        """
        if not bool(self.settings.get("exit_protection.enabled", True)):
            return []
        actions: List[ExitAction] = []
        open_qty = int(position.open_quantity or 0)
        if open_qty <= 0:
            return []
        entry_spread = float(ctx.get("entry_spread_value") or position.entry_price or 0.0)
        current_spread = float(ctx.get("current_spread_value") or ctx.get("current_price") or 0.0)
        collapse_pct = ((entry_spread - current_spread) / abs(entry_spread) * 100.0) if entry_spread else 0.0
        pnl_reliability = str(ctx.get("pnl_reliability") or "UNKNOWN").upper()
        price_status = str(ctx.get("price_status") or "UNKNOWN").upper()
        max_collapse = float(self.settings.get("exit_protection.max_spread_collapse_pct", 55.0))
        unreliable_requires_exit = bool(self.settings.get("exit_protection.exit_on_unreliable_mtm_for_open_position", False))
        premium_decay = str(ctx.get("premium_decay_risk") or ctx.get("premium_decay_state") or "").upper()
        liquidity_state = str(ctx.get("liquidity_state") or ctx.get("selected_leg_liquidity_state") or "").upper()
        quote_age = ctx.get("max_selected_leg_quote_age_seconds")
        try:
            quote_age = None if quote_age in (None, "", "None") else float(quote_age)
        except Exception:
            quote_age = None
        max_age = float(self.settings.get("risk.stale_feed_seconds", 5.0))
        reason = ""
        trigger = ExitTriggerType.PREMIUM_GAIN_PCT.value
        if entry_spread > 0 and current_spread >= 0 and collapse_pct >= max_collapse:
            reason = f"SPREAD_COLLAPSE_HARD_EXIT: spread collapsed {collapse_pct:.1f}% from entry"
            trigger = ExitTriggerType.THETA_DECAY.value
        elif quote_age is not None and quote_age > max_age:
            reason = f"STALE_EXIT_PRICE_HARD_EXIT: selected leg quote age {quote_age:.1f}s > {max_age:.1f}s"
            trigger = ExitTriggerType.TIME_EXIT.value
        elif liquidity_state in {"BAD", "POOR", "DETERIORATED", "ILLIQUID"}:
            reason = f"LIQUIDITY_DETERIORATION_HARD_EXIT: {liquidity_state}"
            trigger = ExitTriggerType.LIQUIDITY_SWEEP_AGAINST.value
        elif premium_decay in {"HIGH", "EXTREME"} and current_spread < entry_spread:
            reason = f"PREMIUM_DECAY_HARD_EXIT: decay={premium_decay}, spread below entry"
            trigger = ExitTriggerType.THETA_DECAY.value
        elif unreliable_requires_exit and (pnl_reliability in {"INVALID", "WARNING", "UNKNOWN"} or price_status in {"STALE_LAST_KNOWN", "INVALID", "UNKNOWN"}):
            reason = f"UNRELIABLE_MTM_HARD_EXIT: price_status={price_status}, pnl_reliability={pnl_reliability}"
            trigger = ExitTriggerType.MANUAL.value
        if not reason:
            return []
        return [ExitAction(
            action_id=f"HEXIT-{position.trade_id}",
            trade_id=position.trade_id,
            decision_id=position.decision_id,
            instrument=position.instrument,
            stage_name="HARD_PROTECTION_EXIT",
            trigger_type=trigger,
            exit_percent=100.0,
            exit_quantity=open_qty,
            reason=reason,
            priority="CRITICAL",
            metadata={"entry_spread_value": entry_spread, "current_spread_value": current_spread, "collapse_pct": round(collapse_pct, 4), "price_status": price_status, "pnl_reliability": pnl_reliability},
        )]

    def evaluate_all(self, positions: Iterable[ManagedPosition], market_context: Dict[str, Any] | None = None) -> List[PartialExitDecision]:
        return [self.evaluate(p, market_context) for p in positions]

    def _build_context(self, p: ManagedPosition, ctx: Dict[str, Any], now: datetime) -> Dict[str, Any]:
        p.update_pnl(ctx.get("prices_by_symbol") or {})
        risk = max(float(p.initial_risk_amount or 0.0), float(p.risk_per_unit or 0.0) * max(p.initial_quantity, 1), 1.0)
        rr_multiple = p.net_pnl / risk if risk else 0.0
        current_spread = float(ctx.get("current_spread_value", ctx.get("current_price", (p.metadata or {}).get("current_spread_value", p.entry_price))) or 0.0)
        entry_spread = float((p.metadata or {}).get("entry_spread_value", p.entry_price) or 0.0)
        premium_gain_pct = ((current_spread - entry_spread) / abs(entry_spread) * 100.0) if entry_spread else 0.0
        context = dict(ctx)
        context.update({
            "net_pnl": p.net_pnl,
            "unrealized_pnl": p.unrealized_pnl,
            "realized_pnl": p.realized_pnl,
            "rr_multiple": round(rr_multiple, 4),
            "premium_gain_pct": round(premium_gain_pct, 4),
            "entry_spread_value": entry_spread,
            "current_spread_value": current_spread,
            "price_status": (p.metadata or {}).get("price_status", ctx.get("price_status", "UNKNOWN")),
            "pnl_reliability": (p.metadata or {}).get("pnl_reliability", ctx.get("pnl_reliability", "UNKNOWN")),
            "time_exit_required": self._is_after(self.no_new_exit_after, now),
            "trailing_stop_hit": self._trailing_hit(p, ctx),
            "breakeven_stop_hit": self._breakeven_hit(p, ctx),
        })
        return context

    def _is_after(self, hhmm: str, now: datetime) -> bool:
        try:
            h, m = [int(x) for x in hhmm.split(":")[:2]]
            return now.time() >= time(hour=h, minute=m)
        except Exception:
            return False

    def _trailing_hit(self, p: ManagedPosition, ctx: Dict[str, Any]) -> bool:
        price = ctx.get("current_price")
        return bool(price is not None and p.trailing_stop is not None and float(price) <= float(p.trailing_stop))

    def _breakeven_hit(self, p: ManagedPosition, ctx: Dict[str, Any]) -> bool:
        price = ctx.get("current_price")
        return bool(price is not None and p.breakeven_armed and p.current_stop is not None and float(price) <= float(p.current_stop))
