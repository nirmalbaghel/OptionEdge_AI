from __future__ import annotations

from statistics import mean
from typing import Any, Dict, List

from .math_utils import atr_like, body, candle_range, clamp, direction, last, safe_float, slope


class CandleFeatureExtractor:
    """Extract compact price-action features from raw OHLCV candles."""

    def extract(self, candles: List[Dict[str, Any]]) -> Dict[str, Any]:
        if not candles:
            return {"available": False, "direction": "NEUTRAL", "score": 50.0, "reasons": ["No candle data"]}
        c = last(candles)
        closes = [safe_float(x.get("close")) for x in candles[-20:] if x.get("close") is not None]
        highs = [safe_float(x.get("high")) for x in candles[-20:] if x.get("high") is not None]
        lows = [safe_float(x.get("low")) for x in candles[-20:] if x.get("low") is not None]
        vols = [safe_float(x.get("volume")) for x in candles[-20:] if x.get("volume") is not None]
        o = safe_float(c.get("open")); h = safe_float(c.get("high")); l = safe_float(c.get("low")); cl = safe_float(c.get("close"))
        rng = candle_range(c) or atr_like(candles)
        bdy = body(c)
        upper_wick = max(0.0, h - max(o, cl))
        lower_wick = max(0.0, min(o, cl) - l)
        atr = atr_like(candles)
        dirn = direction(c)
        avg_volume = mean(vols[:-1]) if len(vols) > 1 else (vols[-1] if vols else 0.0)
        volume_ratio = (vols[-1] / avg_volume) if avg_volume else 1.0
        close_pos = 50.0 if h <= l else ((cl - l) / (h - l)) * 100.0
        close_slope = slope(closes[-6:]) if len(closes) >= 2 else 0.0
        trend_score = clamp(50 + close_slope / max(atr, 1e-9) * 28)
        rejection = "NONE"
        if lower_wick > max(bdy * 1.5, rng * 0.32):
            rejection = "LOWER_WICK_BUYERS"
        if upper_wick > max(bdy * 1.5, rng * 0.32):
            rejection = "UPPER_WICK_SELLERS"
        is_inside = len(candles) >= 2 and h <= safe_float(candles[-2].get("high")) and l >= safe_float(candles[-2].get("low"))
        range_ratio = rng / max(atr, 1e-9)
        return {
            "available": True,
            "direction": dirn,
            "open": o, "high": h, "low": l, "close": cl,
            "body": bdy, "range": rng, "atr": atr,
            "upper_wick": upper_wick, "lower_wick": lower_wick,
            "close_position_pct": round(close_pos, 2),
            "volume_ratio": round(volume_ratio, 3),
            "trend_score": round(trend_score, 2),
            "close_slope": close_slope,
            "rejection": rejection,
            "inside_candle": is_inside,
            "range_ratio": round(range_ratio, 3),
            "recent_high": max(highs) if highs else h,
            "recent_low": min(lows) if lows else l,
            "compression": range_ratio < 0.72,
            "expansion": range_ratio > 1.25,
            "score": round((trend_score + (close_pos if dirn == "BULLISH" else 100-close_pos if dirn == "BEARISH" else 50)) / 2, 2),
            "reasons": self._reasons(dirn, volume_ratio, rejection, is_inside, range_ratio),
        }

    def _reasons(self, direction: str, volume_ratio: float, rejection: str, inside: bool, range_ratio: float) -> List[str]:
        reasons = [f"Last candle is {direction.lower()}"]
        if volume_ratio >= 1.25:
            reasons.append("Volume is higher than recent average")
        elif volume_ratio <= 0.75:
            reasons.append("Volume is weak")
        if rejection != "NONE":
            reasons.append(rejection.replace("_", " ").title())
        if inside:
            reasons.append("Inside candle shows compression/indecision")
        if range_ratio > 1.25:
            reasons.append("Candle range is expanding")
        elif range_ratio < 0.72:
            reasons.append("Candle range is compressed")
        return reasons
