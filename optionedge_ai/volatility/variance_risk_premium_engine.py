from __future__ import annotations

class VarianceRiskPremiumEngine:
    def evaluate(self, implied_vol: float, realized_vol: float) -> dict:
        iv = float(implied_vol or 0.0); rv = float(realized_vol or 0.0)
        vrp = iv * iv - rv * rv
        if iv <= 0 or rv <= 0:
            state = "UNKNOWN"
            rec = "Variance premium unavailable; do not use vol-selling edge."
        elif vrp > 0.015:
            state = "POSITIVE_VRP"
            rec = "Premium appears rich; defined-risk selling may have edge if regime/risk pass."
        elif vrp < -0.008:
            state = "NEGATIVE_VRP"
            rec = "Premium appears cheap; avoid short-vol and consider long-vol structures only with trend."
        else:
            state = "NEUTRAL_VRP"
            rec = "Variance premium is neutral."
        return {"implied_variance": round(iv*iv, 8), "realized_variance": round(rv*rv, 8), "variance_risk_premium": round(vrp, 8), "state": state, "recommendation": rec}
