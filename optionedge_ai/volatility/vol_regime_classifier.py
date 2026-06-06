from __future__ import annotations
from .models import IVRankPercentileSnapshot, RealizedImpliedSnapshot, SkewSnapshot, TermStructureSnapshot


class VolRegimeClassifier:
    def classify(self, iv_rank: IVRankPercentileSnapshot, ri: RealizedImpliedSnapshot, skew: SkewSnapshot, term: TermStructureSnapshot) -> dict:
        reasons = []
        risk = "MEDIUM"
        if iv_rank.iv_percentile >= 80:
            state = "HIGH_IV_REGIME"; risk = "HIGH"; reasons.append("IV percentile >= 80")
        elif iv_rank.iv_percentile <= 20:
            state = "LOW_IV_REGIME"; risk = "LOW"; reasons.append("IV percentile <= 20")
        else:
            state = "NORMAL_IV_REGIME"; reasons.append("IV percentile normal")
        if term.term_state == "FRONT_IV_INVERSION":
            state = "EVENT_OR_EXPIRY_IV_INVERSION"; risk = "EXTREME"; reasons.append("Front expiry IV inversion")
        if skew.skew_state == "STEEP_PUT_SKEW":
            reasons.append("Put skew steep")
            if risk == "LOW": risk = "MEDIUM"
        if ri.state == "IMPLIED_CHEAP_VS_REALIZED" and state != "EVENT_OR_EXPIRY_IV_INVERSION":
            state = "REALIZED_EXPANSION_PRESSURE"; reasons.append("Realized volatility exceeds implied")
        score = 50.0
        score += (iv_rank.iv_percentile - 50.0) * 0.35
        score += 20.0 if term.term_state == "FRONT_IV_INVERSION" else 0.0
        score += min(15.0, abs(skew.put_skew - skew.call_skew) * 100.0)
        score = max(0.0, min(100.0, score))
        return {"vol_regime": state, "vol_risk": risk, "volatility_score": round(score, 2), "reasons": reasons}
