from __future__ import annotations

from typing import Any

from .oi_flow_models import OIFlowConfig
from .call_put_writing_classifier import CallPutWritingClassifier
from .market_participation_score_engine import MarketParticipationScoreEngine
from .oi_trap_risk_detector import OITrapRiskDetector
from .expiry_adjustment_detector import ExpiryAdjustmentDetector


class OptionsFlowStateEngine:
    """Dedicated options-flow state machine used by OIFlowStateEngine."""

    def __init__(self, config: OIFlowConfig | None = None) -> None:
        self.config = config or OIFlowConfig()
        self.writing = CallPutWritingClassifier(self.config)
        self.participation = MarketParticipationScoreEngine()
        self.trap = OITrapRiskDetector()
        self.expiry = ExpiryAdjustmentDetector()

    def evaluate(self, *, state_rows: list[dict[str, Any]], price_delta: float, ce_oi_pct: float, pe_oi_pct: float, base_buildup_state: str, base_flow_state: str, conflict: str) -> dict[str, Any]:
        writing = self.writing.classify(state_rows, underlying_delta=price_delta)
        participation = self.participation.score(
            price_delta=price_delta, ce_oi_pct=ce_oi_pct, pe_oi_pct=pe_oi_pct,
            call_writing=writing["call_writing_strength"], put_writing=writing["put_writing_strength"],
            call_short_covering=writing["call_short_covering"], put_short_covering=writing["put_short_covering"],
        )
        flow_state = base_flow_state
        if participation["fresh_participation"] == "BULLISH":
            flow_state = "BULLISH_FLOW"
        elif participation["fresh_participation"] == "BEARISH":
            flow_state = "BEARISH_FLOW"
        trap = self.trap.detect(
            buildup_state=base_buildup_state,
            flow_state=flow_state,
            call_writing_strength=writing["call_writing_strength"],
            put_writing_strength=writing["put_writing_strength"],
            conflict=conflict,
        )
        decision_impact = "WAIT" if trap["trap_risk"] == "HIGH" else "BOOST" if flow_state in {"BULLISH_FLOW", "BEARISH_FLOW"} else "NEUTRAL"
        return {**writing, **participation, **trap, "options_flow_state": flow_state, "expiry_adjustment_risk": self.expiry.detect(state_rows), "decision_impact": decision_impact}
