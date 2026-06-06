from __future__ import annotations

from typing import Any, Dict, List
from .models import IntelligenceCheck
from .utils import clamp, safe_float


class PositionScalingEngine:
    """Controlled scaling rules: add only to winners, never average losses."""

    def evaluate(self, *, strategy_name: str, trend_day: IntelligenceCheck, continuation: IntelligenceCheck,
                 capital_check: IntelligenceCheck, current_position: Any = None) -> IntelligenceCheck:
        reasons: List[str] = []
        warnings: List[str] = []
        trend_type = str(trend_day.metrics.get("trend_day_type", "NORMAL_DAY"))
        cont = str(continuation.action or "")
        small_cap = bool(capital_check.metrics.get("small_capital_mode", False))
        score = 58.0
        action = "NO_SCALE"
        if small_cap:
            reasons.append("Small-capital mode disables aggressive scaling; use one-lot/low-quantity first.")
            action = "NO_SCALE_SMALL_CAPITAL"
        elif trend_type.startswith("STRONG_") and cont in {"ALLOW", "ALLOW_REDUCED_SIZE"}:
            action = "SCALE_ONLY_AFTER_PROFIT_CONFIRMATION"
            score = 76.0
            reasons.append("Scaling is allowed only after first position is profitable and pullback holds structure.")
            warnings.append("Never average a losing trade; scale only with locked profit or reduced risk.")
        else:
            reasons.append("No scaling edge detected; single entry only.")
        return IntelligenceCheck(
            name="position_scaling_engine",
            approved=True,
            action=action,
            score=round(clamp(score),2),
            severity="WARN" if action.startswith("SCALE") else "INFO",
            reasons=reasons,
            warnings=warnings,
            metrics={"strategy": strategy_name, "scaling_policy": action, "small_capital_mode": small_cap, "trend_day_type": trend_type, "continuation_action": cont, "averaging_down_allowed": False},
        )
