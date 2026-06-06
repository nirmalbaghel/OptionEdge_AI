from __future__ import annotations

from typing import Any, Dict, List
from .models import IntelligenceCheck
from .utils import clamp, safe_float


class ProfitOpportunityReplayEngine:
    """Creates a replay hint for rejected setups so over-conservative exits can be studied."""

    def evaluate_rejection(self, *, decision: Any = None, market: Any = None, chart: Any = None,
                           threshold_check: IntelligenceCheck | None = None, followup_check: IntelligenceCheck | None = None) -> IntelligenceCheck:
        score = 50.0
        reasons: List[str] = []
        warnings: List[str] = []
        action = "LOG_ONLY"
        if threshold_check and not threshold_check.approved:
            gap = safe_float(threshold_check.metrics.get("required_score", 75),75) - safe_float(threshold_check.metrics.get("quality_score",0),0)
            if 0 < gap <= 8:
                score = 72.0
                action = "REPLAY_REJECTED_SETUP"
                reasons.append("Rejected setup was close enough to approval; replay outcome after next candles.")
                warnings.append("If market later moves in rejected direction, mark as possible over-conservative rejection.")
            else:
                reasons.append("Rejected setup was not close enough for opportunity replay priority.")
        else:
            reasons.append("No rejected threshold context available for replay.")
        return IntelligenceCheck(
            name="profit_opportunity_replay_engine",
            approved=True,
            action=action,
            score=round(clamp(score),2),
            severity="INFO" if action == "LOG_ONLY" else "WARN",
            reasons=reasons,
            warnings=warnings,
            metrics={"replay_action": action, "store_virtual_result": action == "REPLAY_REJECTED_SETUP", "compare_after_candles": 3 if action == "REPLAY_REJECTED_SETUP" else 0},
        )
