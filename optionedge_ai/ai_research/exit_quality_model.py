from __future__ import annotations

from typing import Dict

from .models import AIFeatureVector, clamp


class ExitQualityModel:
    def predict(self, f: AIFeatureVector) -> Dict[str, float]:
        decay = clamp(f.premium_decay_risk_score / 100.0)
        tail = clamp(f.tail_risk_score / 100.0)
        slippage = clamp(f.expected_slippage_pct / 3.0)
        poor_liquidity = 1.0 - clamp(f.liquidity_score / 100.0)
        low_ev = 1.0 if f.expected_value < 0 else 0.0
        urgency = clamp(0.25 * decay + 0.25 * tail + 0.20 * slippage + 0.20 * poor_liquidity + 0.10 * low_ev)
        return {"exit_urgency": round(urgency, 4)}
