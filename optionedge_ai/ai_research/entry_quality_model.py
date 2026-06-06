from __future__ import annotations

from typing import Dict

from .models import AIFeatureVector, clamp


class EntryQualityModel:
    def predict(self, f: AIFeatureVector) -> Dict[str, float]:
        score = 0.0
        score += 0.22 * clamp(f.chart_score / 100.0)
        score += 0.15 * clamp(f.regime_confidence / 100.0)
        score += 0.12 * clamp(f.mtf_alignment_score / 100.0)
        score += 0.12 * clamp(f.liquidity_score / 100.0)
        score += 0.10 * clamp(f.spread_score / 100.0)
        score += 0.10 * clamp(f.probability_of_profit)
        score += 0.10 * clamp(f.rr_ratio / 3.0)
        score += 0.09 * clamp(f.trade_quality_score / 100.0)
        return {"entry_quality": round(clamp(score), 4)}
