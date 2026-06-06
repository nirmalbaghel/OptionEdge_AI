from __future__ import annotations

"""Chart-intelligence to entry/exit integration layer.

This module converts the MTF chart-confirmation snapshot into actionable
entry overlays, invalidation rules, target rules, trailing logic, and live-exit
signals.  It deliberately does not generate trades by itself; it only enriches
an already approved strategy/risk/reward decision.
"""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from optionedge_ai.contracts.models import (
    ChartIntelligenceSnapshot,
    EntrySignal,
    ExitPlan,
    ExitSignal,
)


BULLISH_STRATEGIES = {
    "bull_call_spread",
    "bull_put_spread",
    "debit_spread_momentum",
}
BEARISH_STRATEGIES = {
    "bear_put_spread",
    "bear_call_spread",
}
DIRECTIONAL_STRATEGIES = BULLISH_STRATEGIES | BEARISH_STRATEGIES
LONG_GAMMA_STRATEGIES = {
    "long_straddle",
    "long_strangle",
    "gamma_scalping",
    "iv_expansion_breakout",
    "backspread",
}
SHORT_PREMIUM_STRATEGIES = {
    "iron_condor",
    "iron_fly",
    "delta_neutral_short_strangle",
    "delta_neutral_short_straddle",
    "short_strangle",
    "short_straddle",
    "vrp_harvesting",
}


@dataclass
class ChartEntryExitOverlay:
    """Serializable chart-derived execution overlay.

    It can be stored in logs/replay and attached to execution metadata without
    forcing hard dependencies between chart intelligence and execution.
    """

    approved: bool
    strategy_name: str
    direction: str
    score: float
    confidence: float
    entry_gate: str
    entry_adjustments: Dict[str, Any] = field(default_factory=dict)
    stop_loss: Optional[float] = None
    target: Optional[float] = None
    invalidation_rules: List[Dict[str, Any]] = field(default_factory=list)
    exit_rules: List[Dict[str, Any]] = field(default_factory=list)
    trailing_rules: Dict[str, Any] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)
    reasons: List[str] = field(default_factory=list)

    def asdict(self) -> Dict[str, Any]:
        return {
            "approved": self.approved,
            "strategy_name": self.strategy_name,
            "direction": self.direction,
            "score": round(float(self.score), 4),
            "confidence": round(float(self.confidence), 4),
            "entry_gate": self.entry_gate,
            "entry_adjustments": self.entry_adjustments,
            "stop_loss": self.stop_loss,
            "target": self.target,
            "invalidation_rules": self.invalidation_rules,
            "exit_rules": self.exit_rules,
            "trailing_rules": self.trailing_rules,
            "warnings": self.warnings,
            "reasons": self.reasons,
        }


class ChartEntryExitIntegrator:
    """Institutional chart confirmation bridge for entry/exit modules.

    Rules:
    - Chart data is confirmation, not a standalone signal.
    - Directional strategies require chart direction compatibility.
    - Volatility strategies use chart context as a risk modifier and exit guard.
    - Every overlay carries explicit invalidation and exit rules for audit/replay.
    """

    def __init__(
        self,
        min_directional_score: float = 58.0,
        min_directional_confidence: float = 55.0,
        min_volatility_score: float = 45.0,
    ) -> None:
        self.min_directional_score = float(min_directional_score)
        self.min_directional_confidence = float(min_directional_confidence)
        self.min_volatility_score = float(min_volatility_score)

    def build_overlay(
        self,
        chart: ChartIntelligenceSnapshot | None,
        strategy_name: str,
        spot_price: float | None = None,
    ) -> ChartEntryExitOverlay:
        strategy_name = strategy_name or "UNKNOWN"
        if chart is None:
            return ChartEntryExitOverlay(
                approved=False,
                strategy_name=strategy_name,
                direction="UNKNOWN",
                score=0.0,
                confidence=0.0,
                entry_gate="NO_CHART_SNAPSHOT",
                warnings=["No chart intelligence snapshot available"],
                reasons=["Chart confirmation unavailable; use risk engine default policy"],
            )

        direction = (chart.final_direction or "NEUTRAL").upper()
        score = float(chart.chart_score or 0.0)
        confidence = float(chart.confidence or score)
        warnings = list(chart.warnings or [])
        reasons = list(chart.reasons or [])
        entry_gate = "CHART_CONFIRMATION_OK"
        approved = bool(chart.approved)

        expected = self._expected_direction(strategy_name)
        if expected and direction not in {expected, "NEUTRAL"}:
            approved = False
            entry_gate = "CHART_DIRECTION_CONFLICT"
            warnings.append(f"Chart direction {direction} conflicts with {strategy_name} expected {expected}")
        elif expected and direction == "NEUTRAL":
            approved = False
            entry_gate = "CHART_DIRECTION_NEUTRAL_FOR_DIRECTIONAL_STRATEGY"
            warnings.append("Directional strategy requires non-neutral chart confirmation")

        if strategy_name in DIRECTIONAL_STRATEGIES:
            if score < self.min_directional_score or confidence < self.min_directional_confidence:
                approved = False
                entry_gate = "CHART_SCORE_BELOW_DIRECTIONAL_THRESHOLD"
                warnings.append(
                    f"Directional chart confirmation weak: score={score:.1f}, confidence={confidence:.1f}"
                )
        elif strategy_name in SHORT_PREMIUM_STRATEGIES:
            # For short premium, a very strong breakout chart is not a reason to
            # enter; it is a reason to reduce risk or block entries.
            if direction in {"BULLISH", "BEARISH"} and chart.breakout_score >= 70 and chart.mtf_alignment_score >= 65:
                approved = False
                entry_gate = "TREND_BREAKOUT_RISK_FOR_SHORT_PREMIUM"
                warnings.append("Strong MTF breakout context detected; block/avoid short-premium entry")
            elif score < self.min_volatility_score:
                entry_gate = "CHART_WEAK_BUT_NOT_FATAL_FOR_VOL_STRATEGY"
                reasons.append("Chart signal weak; allowed only as volatility/range strategy if risk engine approves")
        elif strategy_name in LONG_GAMMA_STRATEGIES:
            if direction == "NEUTRAL" and chart.breakout_score < 45:
                approved = False
                entry_gate = "NO_DIRECTION_OR_BREAKOUT_FOR_LONG_GAMMA"
                warnings.append("Long-gamma entry requires directional pressure, expansion, or breakout confirmation")

        invalidation_rules = self._build_invalidation_rules(chart, strategy_name)
        exit_rules = self._build_exit_rules(chart, strategy_name)
        trailing_rules = self._build_trailing_rules(chart, strategy_name)
        entry_adjustments = self._build_entry_adjustments(chart, strategy_name, spot_price)

        return ChartEntryExitOverlay(
            approved=approved,
            strategy_name=strategy_name,
            direction=direction,
            score=score,
            confidence=confidence,
            entry_gate=entry_gate,
            entry_adjustments=entry_adjustments,
            stop_loss=chart.invalidation_level,
            target=chart.target_level,
            invalidation_rules=invalidation_rules,
            exit_rules=exit_rules,
            trailing_rules=trailing_rules,
            warnings=warnings,
            reasons=reasons,
        )

    def enrich_entry_signal(
        self,
        entry: EntrySignal,
        chart: ChartIntelligenceSnapshot | None,
        strategy_name: str,
        spot_price: float | None = None,
        hard_reject_on_conflict: bool = True,
    ) -> EntrySignal:
        """Return an EntrySignal enriched with chart gates and invalidation.

        If hard_reject_on_conflict is true, directional/chart conflicts reject the
        entry before execution. This is the safer default for paper/live parity.
        """
        overlay = self.build_overlay(chart, strategy_name, spot_price)
        invalidation = list(entry.invalidation or [])
        invalidation += [rule["type"] for rule in overlay.invalidation_rules if "type" in rule]

        trailing = dict(entry.trailing or {})
        if overlay.trailing_rules:
            trailing["chart_overlay"] = overlay.trailing_rules

        stop_loss = entry.stop_loss
        target = entry.target
        if overlay.stop_loss is not None:
            stop_loss = overlay.stop_loss
        if overlay.target is not None:
            target = overlay.target

        reason = entry.reason
        reason += f" | chart_gate={overlay.entry_gate}; chart_score={overlay.score:.1f}; chart_direction={overlay.direction}"
        if overlay.warnings:
            reason += " | chart_warnings=" + "; ".join(overlay.warnings[:3])

        approved = bool(entry.approved)
        if hard_reject_on_conflict and not overlay.approved and strategy_name in (DIRECTIONAL_STRATEGIES | LONG_GAMMA_STRATEGIES | SHORT_PREMIUM_STRATEGIES):
            approved = False
            invalidation.append("CHART_ENTRY_GATE_FAILED")

        return EntrySignal(
            approved=approved,
            entry_type=entry.entry_type,
            trigger_price=entry.trigger_price,
            stop_loss=stop_loss,
            target=target,
            trailing=trailing or None,
            reason=reason,
            invalidation=sorted(set(invalidation)),
        )

    def enrich_exit_plan(
        self,
        exit_plan: ExitPlan,
        chart: ChartIntelligenceSnapshot | None,
        strategy_name: str,
    ) -> ExitPlan:
        overlay = self.build_overlay(chart, strategy_name)
        stop_rules = list(exit_plan.stop_rules or []) + overlay.invalidation_rules
        target_rules = list(exit_plan.target_rules or [])
        if overlay.target is not None:
            target_rules.append({"type": "CHART_TARGET_LEVEL", "level": overlay.target})
        risk_rules = list(exit_plan.risk_rules or []) + overlay.exit_rules
        adjustment_rules = list(exit_plan.adjustment_rules or [])
        if overlay.trailing_rules:
            adjustment_rules.append({"type": "CHART_TRAILING_RULE", **overlay.trailing_rules})
        return ExitPlan(
            stop_rules=stop_rules,
            target_rules=target_rules,
            time_rules=list(exit_plan.time_rules or []),
            risk_rules=risk_rules,
            adjustment_rules=adjustment_rules,
        )

    def evaluate_chart_exit(
        self,
        current_chart: ChartIntelligenceSnapshot,
        strategy_name: str,
        current_spot: float | None = None,
        entry_direction: str | None = None,
    ) -> ExitSignal:
        """Evaluate whether updated chart context invalidates an open trade."""
        strategy_direction = (entry_direction or self._expected_direction(strategy_name) or "NEUTRAL").upper()
        current_direction = (current_chart.final_direction or "NEUTRAL").upper()

        if current_chart.invalidation_level is not None and current_spot is not None:
            if strategy_direction == "BULLISH" and current_spot <= current_chart.invalidation_level:
                return ExitSignal(True, "CHART_INVALIDATION_LEVEL_BROKEN", current_spot, "HIGH")
            if strategy_direction == "BEARISH" and current_spot >= current_chart.invalidation_level:
                return ExitSignal(True, "CHART_INVALIDATION_LEVEL_BROKEN", current_spot, "HIGH")

        if strategy_direction in {"BULLISH", "BEARISH"} and current_direction not in {strategy_direction, "NEUTRAL"}:
            if current_chart.confidence >= self.min_directional_confidence:
                return ExitSignal(True, "MTF_CHART_DIRECTION_REVERSAL", current_spot, "HIGH")

        if strategy_name in SHORT_PREMIUM_STRATEGIES and current_chart.breakout_score >= 75 and current_chart.mtf_alignment_score >= 70:
            return ExitSignal(True, "SHORT_PREMIUM_BREAKOUT_RISK_EXIT", current_spot, "HIGH")

        if current_chart.approved is False and current_chart.confidence < 35:
            return ExitSignal(True, "CHART_CONFIDENCE_COLLAPSE", current_spot, "NORMAL")

        return ExitSignal(False, "CHART_CONTEXT_STILL_VALID", current_spot, "NORMAL")

    def _expected_direction(self, strategy_name: str) -> Optional[str]:
        if strategy_name in BULLISH_STRATEGIES:
            return "BULLISH"
        if strategy_name in BEARISH_STRATEGIES:
            return "BEARISH"
        return None

    def _build_invalidation_rules(self, chart: ChartIntelligenceSnapshot, strategy_name: str) -> List[Dict[str, Any]]:
        rules: List[Dict[str, Any]] = []
        if chart.invalidation_level is not None:
            rules.append({
                "type": "CHART_INVALIDATION_LEVEL",
                "level": chart.invalidation_level,
                "direction": chart.final_direction,
                "priority": "HIGH",
            })
        rules.append({"type": "MTF_ALIGNMENT_BREAK", "min_alignment_score": 45, "priority": "HIGH"})
        rules.append({"type": "PATTERN_CONFIDENCE_DECAY", "min_confidence": 35, "priority": "NORMAL"})
        if strategy_name in SHORT_PREMIUM_STRATEGIES:
            rules.append({"type": "BREAKOUT_AGAINST_SHORT_PREMIUM", "breakout_score": 70, "priority": "HIGH"})
        if strategy_name in LONG_GAMMA_STRATEGIES:
            rules.append({"type": "NO_FOLLOW_THROUGH_AFTER_BREAKOUT", "max_minutes": 30, "priority": "NORMAL"})
        return rules

    def _build_exit_rules(self, chart: ChartIntelligenceSnapshot, strategy_name: str) -> List[Dict[str, Any]]:
        rules: List[Dict[str, Any]] = [
            {"type": "CHART_DIRECTION_REVERSAL", "min_confidence": 55, "priority": "HIGH"},
            {"type": "VWAP_CONFIRMATION_LOST", "min_vwap_score": 40, "priority": "NORMAL"},
            {"type": "VOLUME_CONFIRMATION_LOST", "min_volume_score": 35, "priority": "NORMAL"},
        ]
        if strategy_name in DIRECTIONAL_STRATEGIES:
            rules.append({"type": "STRUCTURE_FAILURE", "min_structure_score": 45, "priority": "HIGH"})
        if strategy_name in SHORT_PREMIUM_STRATEGIES:
            rules.append({"type": "CHAIN_AND_CHART_EXPANSION_RISK", "priority": "HIGH"})
        if chart.target_level is not None:
            rules.append({"type": "CHART_TARGET_REACHED", "level": chart.target_level, "priority": "NORMAL"})
        return rules

    def _build_trailing_rules(self, chart: ChartIntelligenceSnapshot, strategy_name: str) -> Dict[str, Any]:
        if strategy_name in SHORT_PREMIUM_STRATEGIES:
            return {"mode": "RISK_REDUCTION_ON_BREAKOUT", "breakout_score": 65, "action": "REDUCE_OR_EXIT"}
        if strategy_name in LONG_GAMMA_STRATEGIES:
            return {"mode": "VWAP_OR_SWING_TRAIL", "activate_on_chart_score": 60, "lock_after_target_progress": 0.5}
        return {"mode": "STRUCTURE_TRAIL", "trail_on": "higher_low_lower_high", "vwap_guard": True}

    def _build_entry_adjustments(self, chart: ChartIntelligenceSnapshot, strategy_name: str, spot_price: float | None) -> Dict[str, Any]:
        adjustments: Dict[str, Any] = {
            "chart_score": chart.chart_score,
            "chart_direction": chart.final_direction,
            "mtf_alignment_score": chart.mtf_alignment_score,
            "vwap_score": chart.vwap_score,
            "volume_score": chart.volume_score,
        }
        if spot_price and chart.invalidation_level is not None:
            risk_points = abs(float(spot_price) - float(chart.invalidation_level))
            adjustments["underlying_chart_risk_points"] = round(risk_points, 4)
        if chart.target_level is not None and spot_price:
            reward_points = abs(float(chart.target_level) - float(spot_price))
            adjustments["underlying_chart_reward_points"] = round(reward_points, 4)
        return adjustments
