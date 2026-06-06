from __future__ import annotations

from typing import Any, Dict, List
from .models import IntelligenceCheck
from .utils import clamp, safe_float


class AdaptiveCalibrationEngine:
    """Safe auto-calibration advisor.

    Paper mode can simulate/apply adaptive threshold experiments. Live mode only
    suggests calibration until enough replay evidence exists.
    """

    def __init__(self, settings: Any = None) -> None:
        self.settings = settings

    def _get(self, key: str, default: Any = None) -> Any:
        getter = getattr(self.settings, "get", None) if self.settings is not None else None
        return getter(key, default) if callable(getter) else default

    def evaluate(self, *, mode: str | None, threshold_check: IntelligenceCheck, replay_check: IntelligenceCheck,
                 trend_day: IntelligenceCheck, capital_check: IntelligenceCheck) -> IntelligenceCheck:
        mode = str(mode or self._get("app.mode", "PAPER")).upper()
        required = safe_float(threshold_check.metrics.get("required_score", 75), 75)
        quality = safe_float(threshold_check.metrics.get("quality_score", 0), 0)
        gap = required - quality
        trend_type = str(trend_day.metrics.get("trend_day_type", "NORMAL_DAY"))
        small_cap = bool(capital_check.metrics.get("small_capital_mode", False))
        reasons: List[str] = []
        warnings: List[str] = []
        action = "NO_CALIBRATION"
        score = 55.0
        if replay_check.action == "REPLAY_REJECTED_SETUP" and trend_type.startswith("STRONG_") and 0 < gap <= 6:
            score = 74.0
            action = "SIMULATE_THRESHOLD_RELAXATION"
            reasons.append("Simulate lower threshold only for strong trend continuation and defined-risk reduced-size setups.")
            if mode == "PAPER":
                action = "PAPER_SIMULATE_OR_APPLY_WITH_LOGGING"
            else:
                warnings.append("LIVE mode: calibration is advisory only until replay evidence is sufficient.")
            if small_cap:
                warnings.append("Small-capital mode keeps reduced-size/defined-risk cap even if threshold relaxes.")
        else:
            reasons.append("No safe calibration signal. Keep current threshold.")
        return IntelligenceCheck(
            name="adaptive_calibration_engine",
            approved=True,
            action=action,
            score=round(clamp(score),2),
            severity="WARN" if action != "NO_CALIBRATION" else "INFO",
            reasons=reasons,
            warnings=warnings,
            metrics={"mode": mode, "calibration_action": action, "required_score": round(required,2), "quality_score": round(quality,2), "score_gap": round(gap,2), "trend_day_type": trend_type, "small_capital_mode": small_cap},
        )
