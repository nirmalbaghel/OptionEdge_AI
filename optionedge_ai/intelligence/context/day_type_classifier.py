from __future__ import annotations
from dataclasses import asdict, dataclass
from typing import Any


@dataclass
class DayTypeResult:
    day_type: str
    confidence: float
    data_quality: str
    decision_impact: str
    explanation: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class DayTypeClassifier:
    """Classifies intraday day type from context votes; no direct market fetch."""

    def classify(self, *, cpr_state: str, cpr_width_type: str, vwap_state: str, opening_range_status: str, market_profile_state: str, gap_playbook: str = "") -> DayTypeResult:
        values = " ".join([cpr_state, cpr_width_type, vwap_state, opening_range_status, market_profile_state, gap_playbook]).upper()
        if "INSUFFICIENT" in values and values.count("INSUFFICIENT") >= 3:
            return DayTypeResult("INSUFFICIENT_DATA", 0.0, "INSUFFICIENT", "NEUTRAL", ["Insufficient published intraday context for day-type classification"])
        bullish_breaks = sum(token in values for token in ["CPR_BREAKOUT", "VWAP_ACCEPTANCE_ABOVE", "VWAP_RECLAIM", "OR_BREAKOUT", "VALUE_AREA_BREAKOUT"])
        bearish_breaks = sum(token in values for token in ["CPR_BREAKDOWN", "VWAP_REJECTION_BELOW", "VWAP_LOSS", "OR_BREAKDOWN", "VALUE_AREA_BREAKDOWN"])
        balance = any(token in values for token in ["WIDE_CPR", "INSIDE_OR", "INSIDE_VALUE_AREA", "POC_MAGNET"])
        if bullish_breaks >= 2 or bearish_breaks >= 2:
            direction = "BULLISH" if bullish_breaks > bearish_breaks else "BEARISH"
            return DayTypeResult("TREND_DAY_CANDIDATE", 74.0, "OK", f"BOOST_{direction}", [f"Multiple intraday break/acceptance signals support {direction.lower()} trend-day candidate"])
        if balance:
            return DayTypeResult("MEAN_REVERSION_DAY_CANDIDATE", 64.0, "OK", "WAIT_OR_REDUCE", ["Wide/balanced context favours mean-reversion/range behaviour"])
        return DayTypeResult("RANGE_DAY", 55.0, "OK", "NEUTRAL", ["No strong trend-day confirmation; treat as range/balanced until confirmation"])
