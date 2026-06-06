from __future__ import annotations

from typing import Dict

from .models import AIFeatureVector, clamp


class SlippagePredictionModel:
    def predict(self, f: AIFeatureVector) -> Dict[str, float]:
        spread_bad = 1.0 - clamp(f.spread_score / 100.0)
        liq_bad = 1.0 - clamp(f.liquidity_score / 100.0)
        expected = clamp(f.expected_slippage_pct / 3.0)
        vol_stress = clamp((f.iv_rank or f.iv_percentile) / 100.0)
        risk = clamp(0.35 * spread_bad + 0.30 * liq_bad + 0.20 * expected + 0.15 * vol_stress)
        return {"slippage_risk": round(risk, 4)}
