from __future__ import annotations
from typing import Any, Dict, Iterable
from .decision_fusion_engine import DecisionFusionEngine
from .trade_rejection_engine import TradeRejectionEngine

class FinalTradeDecisionEngine:
    def __init__(self, config=None): self.config=config or {}; self.fusion=DecisionFusionEngine(self.config.get("fusion") or {}); self.rejector=TradeRejectionEngine()
    def decide(self, signals: Iterable[Any], risk_context: Dict[str, Any] | None = None) -> Dict[str, Any]:
        fused=self.fusion.fuse(signals)
        rejection=self.rejector.evaluate(risk_context or {})
        approved=fused.approved_for_next_gate and not rejection["rejected"]
        return {"status":"APPROVED" if approved else "REJECTED", "fusion":fused.to_dict(), "rejection":rejection, "direction":fused.direction, "grade":fused.trade_grade, "confidence":fused.confidence, "final_score":fused.final_score}
