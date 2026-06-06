from __future__ import annotations

from typing import Any, Dict, List
from .models import IntelligenceCheck
from .utils import clamp, safe_float


class TradeFollowupEngine:
    """Keeps almost-good rejected setups on watch for 1-3 candles."""

    def evaluate(self, *, strategy_name: str, quality_score: float, threshold_check: IntelligenceCheck,
                 entry_check: IntelligenceCheck, mtf_check: IntelligenceCheck, continuation_check: IntelligenceCheck,
                 prediction: Dict[str, Any] | None = None) -> IntelligenceCheck:
        prediction = prediction or {}
        q = safe_float(quality_score, 0)
        required = safe_float(threshold_check.metrics.get("required_score", 75), 75)
        gap = required - q
        reasons: List[str] = []
        warnings: List[str] = []
        score = 50.0
        action = "NO_FOLLOWUP"
        approved = True
        missing_confirmation = any("confirm" in str(x).lower() for x in (entry_check.reasons + entry_check.warnings + threshold_check.reasons + threshold_check.warnings))
        if 0 < gap <= 6 and safe_float(mtf_check.score, 0) >= 55:
            score = 75 - gap * 2
            action = "WATCH_NEXT_1_3_CANDLES"
            reasons.append("Setup is close to approval; keep it on watch for next 1-3 candles.")
            if missing_confirmation:
                warnings.append("Do not enter now; re-check after candle confirmation.")
        elif continuation_check.action in {"WAIT_FOR_CONFIRMATION", "ALLOW_REDUCED_SIZE"} and q >= required - 10:
            score = 68
            action = "RECHECK_ON_PULLBACK_HOLD"
            reasons.append("Trend continuation may form; re-check only if pullback holds and momentum returns.")
        else:
            reasons.append("Setup is not close enough for follow-up watch.")
        return IntelligenceCheck(
            name="trade_followup_engine",
            approved=approved,
            action=action,
            score=round(clamp(score), 2),
            severity="INFO" if action == "NO_FOLLOWUP" else "WARN",
            reasons=reasons,
            warnings=warnings,
            metrics={"strategy": strategy_name, "quality_score": round(q,2), "required_score": round(required,2), "score_gap": round(gap,2), "followup_action": action, "next_candles_to_watch": 3 if action != "NO_FOLLOWUP" else 0},
        )
