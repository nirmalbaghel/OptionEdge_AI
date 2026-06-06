from __future__ import annotations

from typing import Any, Dict, List

from .candle_feature_extractor import CandleFeatureExtractor
from .math_utils import clamp, safe_float, weighted_average


class MTFStateBuilder:
    """Build multi-timeframe alignment in a way the dashboard can explain."""

    DEFAULT_WEIGHTS = {"1m": 0.8, "3m": 1.0, "5m": 1.25, "15m": 1.55, "30m": 1.65, "1h": 1.75, "1D": 2.0, "day": 2.0}

    def __init__(self) -> None:
        self.extractor = CandleFeatureExtractor()

    def build(self, mtf_candles: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
        frames: Dict[str, Any] = {}
        bulls = bears = 0.0
        weighted_scores = []
        reasons: List[str] = []
        for tf, candles in (mtf_candles or {}).items():
            f = self.extractor.extract(candles)
            weight = self.DEFAULT_WEIGHTS.get(tf, 1.0)
            score = safe_float(f.get("trend_score"), 50.0)
            direction = str(f.get("direction", "NEUTRAL"))
            if direction == "BULLISH":
                bulls += weight
            elif direction == "BEARISH":
                bears += weight
            weighted_scores.append((score, weight))
            frames[tf] = {**f, "weight": weight, "simple": self._simple_text(tf, f)}
        avg = weighted_average(weighted_scores, 50.0)
        diff = bulls - bears
        if diff > 0.7:
            direction = "BULLISH"
        elif diff < -0.7:
            direction = "BEARISH"
        else:
            direction = "NEUTRAL"
        confidence = clamp(50 + abs(diff) * 8 + abs(avg - 50) * 0.6)
        if direction == "BULLISH":
            reasons.append("Most important timeframes are supporting upside")
        elif direction == "BEARISH":
            reasons.append("Most important timeframes are supporting downside")
        else:
            reasons.append("Timeframes are mixed, so direction is not clean")
        return {
            "direction": direction,
            "confidence": round(confidence, 2),
            "score": round(avg, 2),
            "bull_weight": round(bulls, 2),
            "bear_weight": round(bears, 2),
            "frames": frames,
            "reasons": reasons,
            "plain_english": self._plain(direction, confidence),
        }

    def _simple_text(self, tf: str, f: Dict[str, Any]) -> str:
        if not f.get("available"):
            return f"{tf}: data unavailable"
        d = str(f.get("direction", "NEUTRAL")).lower()
        extra = "strong" if safe_float(f.get("volume_ratio"), 1.0) >= 1.25 else "normal"
        return f"{tf}: {d} pressure, {extra} volume"

    def _plain(self, direction: str, confidence: float) -> str:
        if direction == "BULLISH":
            return "Higher and lower timeframes are mostly supporting the upside."
        if direction == "BEARISH":
            return "Higher and lower timeframes are mostly supporting the downside."
        return "Timeframes are mixed; wait for confirmation before taking direction."
