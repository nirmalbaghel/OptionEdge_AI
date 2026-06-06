from __future__ import annotations

from typing import Any, Dict, Iterable

from .models import IntelligenceCheck, TradeIntelligenceDecision


class MissedOpportunityAnalyzer:
    """Creates an audit hint when the system may be too conservative.

    It does not approve trades. It tags rejected decisions so the dashboard can
    explain whether a rejection was a hard risk block or a candidate for later
    re-check after 1-3 candles.
    """

    def build_hint(self, *, decision: TradeIntelligenceDecision, checks: Iterable[IntelligenceCheck]) -> Dict[str, Any]:
        checks = list(checks or [])
        by_name = {c.name: c for c in checks}
        trend = by_name.get("trend_day_classifier")
        lunch = by_name.get("lunch_chop_context_analyzer")
        cont = by_name.get("trend_continuation_permission_engine")
        adaptive = by_name.get("adaptive_threshold_engine")
        if not trend or not adaptive:
            return {"status": "NOT_AVAILABLE"}
        trend_type = trend.metrics.get("trend_day_type")
        trend_dir = trend.metrics.get("trend_day_direction")
        lunch_ctx = lunch.metrics.get("lunch_context") if lunch else "UNKNOWN"
        required = adaptive.metrics.get("required_score")
        actual = adaptive.metrics.get("quality_score")
        gap = round(float(required or 0) - float(actual or 0), 2)
        review = "NORMAL_REJECTION"
        next_action = "No follow-up required unless a new clean setup forms."
        if str(trend_type).startswith("STRONG_") and lunch_ctx in {"HEALTHY_TREND_PULLBACK", "CONTINUATION_SETUP_FORMING"} and 0 < gap <= 7:
            review = "POSSIBLE_OVER_CONSERVATIVE_REJECTION"
            next_action = "Re-check the same setup after the next 1-3 candles; allow only if entry confirmation and risk gates improve."
        elif cont and cont.action == "WAIT_FOR_CONFIRMATION":
            review = "CORRECT_WAIT_DECISION"
            next_action = "Wait for 1m/3m/5m confirmation before considering reduced-size continuation trade."
        return {
            "status": review,
            "trend_day_type": trend_type,
            "trend_day_direction": trend_dir,
            "lunch_context": lunch_ctx,
            "required_score": required,
            "actual_score": actual,
            "score_gap": gap,
            "next_action": next_action,
        }
