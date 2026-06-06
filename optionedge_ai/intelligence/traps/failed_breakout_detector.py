from __future__ import annotations
from dataclasses import asdict, dataclass
from typing import Any

@dataclass
class FailedBreakoutResult:
    fake_breakout_status: str
    fake_breakdown_status: str
    failed_orb_status: str
    failed_vwap_status: str
    failed_cpr_status: str
    confidence: float
    data_quality: str
    decision_impact: str
    explanation: list[str]
    def to_dict(self) -> dict[str, Any]: return asdict(self)

class FailedBreakoutDetector:
    def evaluate(self, *, intraday: dict[str, Any], order_flow: dict[str, Any]) -> FailedBreakoutResult:
        v = lambda k: str(intraday.get(k, "")).upper()
        ov = lambda k: str(order_flow.get(k, "")).upper()
        low_volume = "LOW_VOLUME" in ov("volume_expansion_status") or "WEAK" in ov("breakout_volume_quality")
        climax = "CLIMAX" in ov("volume_climax_status")
        failed_orb = "FAILED_ORB" if ("OR_BREAKOUT" in v("opening_range_status") and low_volume) else "FAILED_ORB_BREAKDOWN" if ("OR_BREAKDOWN" in v("opening_range_status") and low_volume) else "NO_FAILED_ORB"
        failed_vwap = "FAILED_VWAP_RECLAIM" if ("VWAP_RECLAIM" in v("vwap_state") and low_volume) else "FAILED_VWAP_LOSS" if ("VWAP_LOSS" in v("vwap_state") and low_volume) else "NO_FAILED_VWAP"
        failed_cpr = "FAILED_CPR_BREAKOUT" if ("CPR_BREAKOUT" in v("cpr_breakout_status") and low_volume) else "FAILED_CPR_BREAKDOWN" if ("CPR_BREAKDOWN" in v("cpr_breakout_status") and low_volume) else "NO_FAILED_CPR"
        fake_bo = any(x.startswith("FAILED") and "BREAKDOWN" not in x and x != "NO_FAILED_VWAP" for x in [failed_orb, failed_vwap, failed_cpr])
        fake_bd = any("BREAKDOWN" in x or "LOSS" in x for x in [failed_orb, failed_vwap, failed_cpr])
        if fake_bo or fake_bd or climax:
            impact = "BLOCK" if low_volume and climax else "WAIT"
            conf = 78.0 if impact == "BLOCK" else 64.0
            return FailedBreakoutResult("FAKE_BREAKOUT_RISK" if fake_bo else "NO_FAKE_BREAKOUT", "FAKE_BREAKDOWN_RISK" if fake_bd else "NO_FAKE_BREAKDOWN", failed_orb, failed_vwap, failed_cpr, conf, "OK", impact, ["Breakout/breakdown lacks volume quality or has exhaustion risk"])
        return FailedBreakoutResult("NO_FAKE_BREAKOUT", "NO_FAKE_BREAKDOWN", failed_orb, failed_vwap, failed_cpr, 42.0, "OK", "NEUTRAL", ["No failed breakout/fakeout context detected"])
