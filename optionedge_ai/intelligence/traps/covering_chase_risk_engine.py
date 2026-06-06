from __future__ import annotations
from dataclasses import asdict, dataclass
from typing import Any

@dataclass
class CoveringChaseRiskResult:
    covering_chase_risk: str
    confidence: float
    decision_impact: str
    explanation: list[str]
    def to_dict(self) -> dict[str, Any]: return asdict(self)

class CoveringChaseRiskEngine:
    def __init__(self, penalty: float = 18.0) -> None: self.penalty = penalty
    def evaluate(self, *, oi_flow: dict[str, Any], intraday: dict[str, Any], order_flow: dict[str, Any]) -> CoveringChaseRiskResult:
        covering = str(oi_flow.get("covering_only_warning", "")).upper() == "YES" or str(oi_flow.get("buildup_state", "")).upper() in {"SHORT_COVERING", "LONG_UNWINDING"}
        volume_ok = str(order_flow.get("volume_expansion_status", "")).upper() == "VOLUME_EXPANSION"
        context_ok = any(str(intraday.get(k, "")).upper() in {"OR_BREAKOUT", "CPR_BREAKOUT", "VWAP_RECLAIM", "VALUE_AREA_BREAKOUT_ACCEPTANCE", "OR_BREAKDOWN", "CPR_BREAKDOWN", "VWAP_LOSS", "VALUE_AREA_BREAKDOWN_ACCEPTANCE"} for k in ["opening_range_status", "cpr_breakout_status", "vwap_state", "market_profile_state"])
        if covering and not (volume_ok and context_ok):
            return CoveringChaseRiskResult("COVERING_ONLY_CHASE_RISK", 72.0, "REDUCE", ["Covering/unwinding move lacks intraday context + volume confirmation; reduce chase confidence"])
        if covering:
            return CoveringChaseRiskResult("COVERING_CONFIRMED_BY_CONTEXT", 58.0, "NEUTRAL", ["Covering move has context and volume confirmation; not standalone approval"])
        return CoveringChaseRiskResult("NO_COVERING_CHASE_RISK", 45.0, "NEUTRAL", ["No covering-only chase warning"])
