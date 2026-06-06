from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List

from optionedge_ai.contracts.models import ChartIntelligenceSnapshot, StrategyCandidate


@dataclass(frozen=True)
class ChartStrategyScoreImpact:
    approved: bool
    direction: str
    score_delta: float
    reasons: List[str] = field(default_factory=list)
    penalties: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)


class ChartStrategyScoreIntegrator:
    """Apply chart intelligence as confirmation, not as a standalone signal."""

    BULLISH_STRATEGIES = {"bull_call_spread", "bull_put_spread", "debit_spread_momentum"}
    BEARISH_STRATEGIES = {"bear_put_spread", "bear_call_spread"}
    NEUTRAL_STRATEGIES = {"iron_condor", "iron_fly", "delta_neutral_short_strangle", "delta_neutral_short_straddle", "short_strangle", "short_straddle"}
    LONG_GAMMA_STRATEGIES = {"long_straddle", "long_strangle", "gamma_scalping", "iv_expansion_breakout", "backspread"}

    def evaluate(self, strategy_name: str, chart: ChartIntelligenceSnapshot | None, max_weight: float = 15.0) -> ChartStrategyScoreImpact:
        if chart is None:
            return ChartStrategyScoreImpact(True, "UNKNOWN", 0.0, warnings_to_reasons(["No chart snapshot supplied"]))
        reasons: List[str] = []
        penalties: List[str] = []
        name = strategy_name.lower()
        direction = chart.final_direction.upper()
        normalized_conf = max(0.0, min(1.0, float(chart.confidence) / 100.0))
        delta = max_weight * normalized_conf if chart.approved else -max_weight * 0.4

        if name in self.BULLISH_STRATEGIES and direction == "BEARISH":
            penalties.append("Bullish strategy conflicts with bearish MTF chart context")
            delta -= max_weight
        elif name in self.BEARISH_STRATEGIES and direction == "BULLISH":
            penalties.append("Bearish strategy conflicts with bullish MTF chart context")
            delta -= max_weight
        elif name in self.NEUTRAL_STRATEGIES and direction in {"BULLISH", "BEARISH"} and chart.breakout_score >= 65:
            penalties.append("Short-premium/neutral strategy penalized during directional breakout context")
            delta -= max_weight * 0.6
        elif name in self.LONG_GAMMA_STRATEGIES and chart.breakout_score >= 60:
            reasons.append("Long-gamma strategy benefits from breakout/expansion chart context")
            delta += max_weight * 0.35
        else:
            reasons.append("Chart context does not conflict with strategy profile")

        if chart.vwap_score >= 60:
            reasons.append("VWAP confirmation supports entry timing")
        if chart.volume_score >= 60:
            reasons.append("Volume confirmation supports chart signal")
        if not chart.approved:
            penalties.append("Chart confirmation below configured threshold")

        return ChartStrategyScoreImpact(
            approved=not any("conflicts" in p.lower() for p in penalties),
            direction=direction,
            score_delta=round(delta, 4),
            reasons=reasons,
            penalties=penalties,
            metadata={
                "chart_score": chart.chart_score,
                "chart_confidence": chart.confidence,
                "mtf_alignment_score": chart.mtf_alignment_score,
                "breakout_score": chart.breakout_score,
                "vwap_score": chart.vwap_score,
                "volume_score": chart.volume_score,
            },
        )

    def apply_to_candidate(self, candidate: StrategyCandidate, chart: ChartIntelligenceSnapshot | None, max_weight: float = 15.0) -> StrategyCandidate:
        impact = self.evaluate(candidate.profile.name, chart, max_weight)
        candidate.score += impact.score_delta
        candidate.reasons.extend(impact.reasons)
        candidate.penalties.extend(impact.penalties)
        candidate.score_breakdown["chart_strategy_overlay"] = impact.score_delta
        return candidate


def warnings_to_reasons(warnings: List[str]) -> List[str]:
    return [f"Chart integration: {w}" for w in warnings]


__all__ = ["ChartStrategyScoreIntegrator", "ChartStrategyScoreImpact"]
