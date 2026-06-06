from __future__ import annotations

from typing import Any, Dict

from .models import IntelligenceCheck
from .utils import clamp, enum_value, safe_float


class LunchChopContextAnalyzer:
    """Separates true lunch chop from healthy trend-day pullback.

    A strong trend day should not be rejected only because the clock is in the
    lunch window. The gate still blocks random chop, but allows continuation
    review when higher-timeframe trend and pullback quality are good.
    """

    def evaluate(self, *, regime: Any, mtf_check: IntelligenceCheck, trend_day: IntelligenceCheck, chart: Any, prediction: Dict[str, Any] | None = None) -> IntelligenceCheck:
        prediction = prediction or {}
        segment = str(getattr(regime, "time_segment", "") or "").upper()
        primary = enum_value(getattr(regime, "primary_regime", "UNKNOWN"))
        chop_score = safe_float(getattr(regime, "chop_score", 0), 0)
        range_score = safe_float(getattr(regime, "range_score", 0), 0)
        trend_score = safe_float(getattr(regime, "trend_score", 0), 0)
        chart_score = safe_float(getattr(chart, "chart_score", 0), 0)
        fakeout = str(prediction.get("fakeout_risk") or "").upper()
        wants_wait = "WAIT" in str(prediction.get("trade_permission_impact") or "").upper() or "WAIT" in str(prediction.get("entry_quality_grade") or "").upper()
        trend_type = str(trend_day.metrics.get("trend_day_type", "NORMAL_DAY"))
        trend_dir = str(trend_day.metrics.get("trend_day_direction", "NEUTRAL"))
        structure_dir = str(mtf_check.metrics.get("structure_direction", "NEUTRAL"))
        setup_dir = str(mtf_check.metrics.get("setup_direction", "NEUTRAL"))
        entry_dirs = mtf_check.metrics.get("entry_directions", []) or []
        mtf_score = safe_float(mtf_check.score, 0)

        is_lunch = "LUNCH" in segment
        score = 55.0
        score += 18.0 if trend_type.startswith("STRONG_") else (8.0 if trend_type.startswith("MODERATE_") else 0.0)
        score += 10.0 if structure_dir == trend_dir and setup_dir in {trend_dir, "NEUTRAL"} else -12.0
        score += 8.0 if chart_score >= 70 else 0.0
        score += max(0.0, mtf_score - 50.0) * 0.18
        score -= max(0.0, chop_score - 62.0) * 0.40
        score -= max(0.0, range_score - trend_score) * 0.25
        score -= 12.0 if fakeout in {"HIGH", "VERY_HIGH", "EXTREME"} else 0.0
        score -= 6.0 if wants_wait else 0.0
        score = clamp(score)

        if not is_lunch:
            context = "NOT_LUNCH_SEGMENT"
            action = "ALLOW"
            approved = True
        elif trend_type.startswith("STRONG_") and score >= 62 and structure_dir == trend_dir:
            context = "HEALTHY_TREND_PULLBACK" if setup_dir in {"NEUTRAL", trend_dir} else "CONTINUATION_SETUP_FORMING"
            action = "ALLOW_REDUCED_SIZE" if wants_wait or entry_dirs and any(d != trend_dir for d in entry_dirs) else "ALLOW"
            approved = True
        elif is_lunch and score >= 55 and trend_type.startswith("MODERATE_"):
            context = "CONTINUATION_SETUP_FORMING"
            action = "WAIT"
            approved = True
        else:
            context = "TRUE_LUNCH_CHOP" if is_lunch else "NO_TRADE_NOISE"
            action = "WAIT"
            approved = False if is_lunch and chop_score >= 65 else True

        reasons = [f"Lunch context={context}, score={round(score,2)}, segment={segment or 'UNKNOWN'}, trend_day={trend_type}"]
        warnings = []
        if context in {"TRUE_LUNCH_CHOP", "NO_TRADE_NOISE"}:
            warnings.append("Lunch/range behavior is not clean enough for fresh directional risk")
        if action == "ALLOW_REDUCED_SIZE":
            warnings.append("Continuation is acceptable only with reduced size and defined risk")
        return IntelligenceCheck(
            name="lunch_chop_context_analyzer",
            approved=approved,
            action=action,
            score=round(score, 2),
            severity="WARN" if action in {"WAIT", "ALLOW_REDUCED_SIZE"} else "INFO",
            reasons=reasons,
            warnings=warnings,
            metrics={
                "time_segment": segment or "UNKNOWN",
                "lunch_context": context,
                "lunch_context_score": round(score, 2),
                "trend_day_type": trend_type,
                "trend_day_direction": trend_dir,
                "structure_direction": structure_dir,
                "setup_direction": setup_dir,
                "entry_directions": entry_dirs,
                "fakeout_risk": fakeout or "UNKNOWN",
                "prediction_wants_wait": wants_wait,
                "regime": primary,
            },
        )
