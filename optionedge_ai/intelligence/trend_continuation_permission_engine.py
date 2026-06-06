from __future__ import annotations

from typing import Any, Dict

from .models import IntelligenceCheck
from .utils import clamp, safe_float


class TrendContinuationPermissionEngine:
    """Allows controlled trend-continuation trades after a pullback.

    This is not a trade generator. It only grants permission to reduce the hard
    score threshold when trend-day, MTF, entry, premium, and risk conditions are
    jointly acceptable.
    """

    def evaluate(self, *, strategy_name: str, mtf_check: IntelligenceCheck, trend_day: IntelligenceCheck, lunch_context: IntelligenceCheck, premium_check: IntelligenceCheck, risk_check: IntelligenceCheck | None, entry_check: IntelligenceCheck | None, prediction: Dict[str, Any] | None = None) -> IntelligenceCheck:
        prediction = prediction or {}
        strategy = (strategy_name or "").lower()
        is_directional = any(x in strategy for x in ("bull", "bear", "momentum", "breakout", "put_spread", "call_spread", "oi_shift"))
        trend_type = str(trend_day.metrics.get("trend_day_type", "NORMAL_DAY"))
        trend_dir = str(trend_day.metrics.get("trend_day_direction", "NEUTRAL"))
        lunch_ctx = str(lunch_context.metrics.get("lunch_context", "UNKNOWN"))
        structure_dir = str(mtf_check.metrics.get("structure_direction", "NEUTRAL"))
        setup_dir = str(mtf_check.metrics.get("setup_direction", "NEUTRAL"))
        mtf_score = safe_float(mtf_check.score, 0)
        premium_score = safe_float(premium_check.score, 50)
        risk_score = safe_float(risk_check.score if risk_check else 70, 70)
        entry_score = safe_float(entry_check.score if entry_check else 70, 70)
        fakeout = str(prediction.get("fakeout_risk") or "").upper()
        no_trade_risk = str(prediction.get("no_trade_risk") or "").upper()

        direction_matches_strategy = (
            (trend_dir == "BULLISH" and any(x in strategy for x in ("bull", "call", "long")))
            or (trend_dir == "BEARISH" and any(x in strategy for x in ("bear", "put", "short")))
            or not is_directional
        )

        score = 30.0
        score += 24.0 if trend_type.startswith("STRONG_") else (12.0 if trend_type.startswith("MODERATE_") else 0.0)
        score += 18.0 if structure_dir == trend_dir and setup_dir in {trend_dir, "NEUTRAL"} else -18.0
        score += 12.0 if lunch_ctx in {"HEALTHY_TREND_PULLBACK", "CONTINUATION_SETUP_FORMING", "NOT_LUNCH_SEGMENT"} else -12.0
        score += max(0.0, mtf_score - 50.0) * 0.20
        score += max(0.0, premium_score - 55.0) * 0.12
        score += max(0.0, risk_score - 60.0) * 0.12
        score += max(0.0, entry_score - 55.0) * 0.15
        score += 8.0 if direction_matches_strategy else -20.0
        score -= 14.0 if fakeout in {"HIGH", "VERY_HIGH", "EXTREME"} else 0.0
        score -= 18.0 if no_trade_risk in {"HIGH", "VERY_HIGH", "EXTREME"} else 0.0
        score = clamp(score)

        reasons = []
        hard = []
        if not is_directional:
            reasons.append("Non-directional strategy: continuation permission is neutral, not a bullish/bearish override")
        if trend_dir not in {"BULLISH", "BEARISH"}:
            hard.append("No strong continuation direction detected")
        if is_directional and not direction_matches_strategy:
            hard.append(f"Strategy {strategy_name} does not match trend-day direction {trend_dir}")
        if structure_dir != trend_dir:
            hard.append(f"30m/15m structure {structure_dir} is not aligned with trend-day direction {trend_dir}")
        if fakeout in {"HIGH", "VERY_HIGH", "EXTREME"}:
            hard.append(f"Fakeout risk is {fakeout}; continuation override blocked")
        if no_trade_risk in {"HIGH", "VERY_HIGH", "EXTREME"}:
            hard.append(f"No-trade risk is {no_trade_risk}; continuation override blocked")

        if hard:
            approved = False
            action = "REJECT"
        elif score >= 72 and trend_type.startswith("STRONG_"):
            approved = True
            action = "ALLOW_REDUCED_SIZE" if lunch_context.action != "ALLOW" or entry_score < 75 else "ALLOW"
        elif score >= 62 and lunch_ctx == "CONTINUATION_SETUP_FORMING":
            approved = True
            action = "WAIT_FOR_CONFIRMATION"
        else:
            approved = False
            action = "WAIT"

        return IntelligenceCheck(
            name="trend_continuation_permission_engine",
            approved=approved,
            action=action,
            score=round(score, 2),
            severity="INFO" if action == "ALLOW" else ("WARN" if action in {"ALLOW_REDUCED_SIZE", "WAIT_FOR_CONFIRMATION", "WAIT"} else "BLOCK"),
            reasons=hard or reasons or [f"Continuation permission={action}, score={round(score,2)}, trend={trend_type} {trend_dir}"],
            warnings=[] if action == "ALLOW" else ["Continuation trade requires reduced size, strict stop, and defined risk"] if action == "ALLOW_REDUCED_SIZE" else ["Wait for entry confirmation before allowing continuation trade"],
            metrics={
                "continuation_permission": action,
                "continuation_score": round(score, 2),
                "trend_day_type": trend_type,
                "trend_day_direction": trend_dir,
                "lunch_context": lunch_ctx,
                "structure_direction": structure_dir,
                "setup_direction": setup_dir,
                "direction_matches_strategy": direction_matches_strategy,
                "fakeout_risk": fakeout or "UNKNOWN",
                "no_trade_risk": no_trade_risk or "UNKNOWN",
            },
        )
