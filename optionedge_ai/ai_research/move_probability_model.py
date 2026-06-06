from __future__ import annotations

import math
from typing import Any, Dict

from .models import AIFeatureVector, clamp


class MoveProbabilityModel:
    """Transparent probability model for breakout/range probabilities."""

    def predict(self, f: AIFeatureVector, calibration: Dict[str, Any] | None = None) -> Dict[str, float]:
        chart = clamp(f.chart_score / 100.0)
        regime_conf = clamp(f.regime_confidence / 100.0)
        vol = clamp((f.iv_rank or f.iv_percentile) / 100.0)
        expected = clamp(f.expected_move_pct / 2.5)
        liquidity = clamp(f.liquidity_score / 100.0)
        spread_quality = clamp(f.spread_score / 100.0)
        pred = clamp(f.market_prediction_score / 100.0)
        trend_hint = 0.18 if any(x in f.regime.upper() for x in ("TREND", "BREAKOUT", "MOMENTUM")) else -0.10
        range_hint = 0.22 if any(x in f.regime.upper() for x in ("RANGE", "SIDEWAYS", "CHOP")) else 0.0
        breakout = clamp(0.20 + 0.26 * chart + 0.16 * regime_conf + 0.13 * expected + 0.11 * pred + trend_hint - 0.08 * (1.0 - liquidity))
        range_prob = clamp(0.18 + 0.20 * (1.0 - abs(chart - 0.50) * 2.0) + 0.18 * spread_quality + 0.16 * (1.0 - expected) + range_hint)
        regime_probability = clamp(0.25 + 0.25 * regime_conf + 0.20 * chart + 0.15 * liquidity + 0.15 * spread_quality)
        return {
            "regime_probability": round(regime_probability, 4),
            "breakout_probability": round(breakout, 4),
            "range_probability": round(range_prob, 4),
        }
