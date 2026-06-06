from __future__ import annotations
from dataclasses import asdict, dataclass
from typing import Any
from .stop_hunt_detector import StopHuntDetector
from .failed_breakout_detector import FailedBreakoutDetector
from .covering_chase_risk_engine import CoveringChaseRiskEngine

@dataclass
class TrapFakeoutResult:
    trap_type: str
    fake_breakout_status: str
    fake_breakdown_status: str
    stop_hunt_status: str
    failed_orb_status: str
    failed_vwap_status: str
    failed_cpr_status: str
    covering_chase_risk: str
    trap_confidence: float
    trap_decision_impact: str
    trap_explanation: list[str]
    data_quality: str
    def to_dict(self) -> dict[str, Any]: return asdict(self)

class TrapFakeoutEngine:
    def __init__(self, *, trap_block_threshold: float = 78.0, trap_wait_threshold: float = 58.0, stop_hunt_wick_ratio: float = 0.45, covering_chase_penalty: float = 18.0) -> None:
        self.trap_block_threshold = trap_block_threshold
        self.trap_wait_threshold = trap_wait_threshold
        self.stop_hunt = StopHuntDetector(stop_hunt_wick_ratio)
        self.failed = FailedBreakoutDetector()
        self.covering = CoveringChaseRiskEngine(covering_chase_penalty)
    def evaluate(self, *, candles: list[dict[str, Any]] | None, intraday: dict[str, Any], order_flow: dict[str, Any], oi_flow: dict[str, Any]) -> TrapFakeoutResult:
        sh = self.stop_hunt.evaluate(candles)
        fb = self.failed.evaluate(intraday=intraday, order_flow=order_flow)
        cr = self.covering.evaluate(oi_flow=oi_flow, intraday=intraday, order_flow=order_flow)
        score = max(sh.confidence if sh.stop_hunt_status != "NO_STOP_HUNT" else 0, fb.confidence if ("RISK" in fb.fake_breakout_status or "RISK" in fb.fake_breakdown_status) else 0, cr.confidence if "RISK" in cr.covering_chase_risk else 0)
        explanations = sh.explanation + fb.explanation + cr.explanation
        if score >= self.trap_block_threshold:
            impact = "BLOCK"
        elif score >= self.trap_wait_threshold:
            impact = "WAIT"
        elif cr.decision_impact == "REDUCE":
            impact = "REDUCE"
        else:
            impact = "NEUTRAL"
        if "ABOVE" in sh.stop_hunt_status or fb.fake_breakout_status == "FAKE_BREAKOUT_RISK":
            trap_type = "BULL_TRAP_RISK"
        elif "BELOW" in sh.stop_hunt_status or fb.fake_breakdown_status == "FAKE_BREAKDOWN_RISK":
            trap_type = "BEAR_TRAP_RISK"
        elif "RISK" in cr.covering_chase_risk:
            trap_type = "COVERING_CHASE_TRAP_RISK"
        else:
            trap_type = "NO_TRAP"
        dq = "INSUFFICIENT" if sh.data_quality == "INSUFFICIENT" and fb.data_quality == "INSUFFICIENT" else "OK"
        return TrapFakeoutResult(trap_type, fb.fake_breakout_status, fb.fake_breakdown_status, sh.stop_hunt_status, fb.failed_orb_status, fb.failed_vwap_status, fb.failed_cpr_status, cr.covering_chase_risk, round(score, 2), impact, explanations, dq)
