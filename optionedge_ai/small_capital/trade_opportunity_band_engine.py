from __future__ import annotations
class TradeOpportunityBandEngine:
    def band(self, score: float) -> str:
        s = float(score or 0.0)
        if s >= 82: return "A_GRADE_TRADE"
        if s >= 68: return "B_GRADE_REDUCED_SIZE"
        if s >= 55: return "C_GRADE_PAPER_ONLY"
        return "REJECT_LOW_EFFICIENCY"
