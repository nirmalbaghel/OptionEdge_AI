from __future__ import annotations
from optionedge_ai.common.numerics import safe_float

class TradeGradeEngine:
    def grade(self, final_score: float, confidence: float, risk_score: float = 0.0, conflict_score: float = 0.0) -> str:
        adjusted=safe_float(final_score)*0.55+safe_float(confidence)*0.35-safe_float(risk_score)*0.25-safe_float(conflict_score)*0.35
        return "A+" if adjusted>=86 else "A" if adjusted>=76 else "B" if adjusted>=64 else "C" if adjusted>=52 else "REJECT"
