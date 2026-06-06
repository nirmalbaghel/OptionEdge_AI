from __future__ import annotations
from .models import IVRankPercentileSnapshot, TermStructureSnapshot


class VolCrushRiskEngine:
    def evaluate(self, iv_rank: IVRankPercentileSnapshot, term: TermStructureSnapshot, event_score: float | None = None) -> dict:
        prob = 0.15
        reasons = []
        if iv_rank.iv_percentile >= 80:
            prob += 0.35; reasons.append("High IV percentile")
        elif iv_rank.iv_percentile >= 65:
            prob += 0.18; reasons.append("Elevated IV percentile")
        if term.term_state == "FRONT_IV_INVERSION":
            prob += 0.28; reasons.append("Front IV inversion/event premium")
        if event_score is not None and event_score < 40:
            prob += 0.16; reasons.append("Event risk score weak")
        prob = max(0.0, min(0.95, prob))
        risk = "EXTREME" if prob >= 0.70 else "HIGH" if prob >= 0.50 else "MEDIUM" if prob >= 0.30 else "LOW"
        return {"vol_crush_probability": round(prob, 4), "vol_crush_risk": risk, "reasons": reasons or ["No elevated vol-crush condition"]}
