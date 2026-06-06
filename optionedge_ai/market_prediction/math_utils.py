from __future__ import annotations

from statistics import mean
from typing import Any, Dict, Iterable, List, Optional


def safe_float(value: Any, default: float = 0.0) -> float:
    try:
        if value in (None, "", "None", "null"):
            return default
        return float(value)
    except Exception:
        return default


def clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, float(value)))


def pct_score(value: float, neutral: float = 0.0, scale: float = 1.0) -> float:
    if scale == 0:
        return 50.0
    return clamp(50.0 + ((value - neutral) / scale) * 50.0)


def weighted_average(items: Iterable[tuple[float, float]], default: float = 50.0) -> float:
    total_weight = 0.0
    total = 0.0
    for score, weight in items:
        w = max(0.0, float(weight))
        total += float(score) * w
        total_weight += w
    return default if total_weight <= 0 else total / total_weight


def last(candles: List[Dict[str, Any]]) -> Dict[str, Any]:
    return candles[-1] if candles else {}


def body(c: Dict[str, Any]) -> float:
    return abs(safe_float(c.get("close")) - safe_float(c.get("open")))


def candle_range(c: Dict[str, Any]) -> float:
    return max(0.0, safe_float(c.get("high")) - safe_float(c.get("low")))


def direction(c: Dict[str, Any]) -> str:
    o = safe_float(c.get("open")); cl = safe_float(c.get("close"))
    if cl > o: return "BULLISH"
    if cl < o: return "BEARISH"
    return "NEUTRAL"


def ranges(candles: List[Dict[str, Any]], n: int = 14) -> List[float]:
    return [candle_range(x) for x in candles[-n:] if candle_range(x) > 0]


def atr_like(candles: List[Dict[str, Any]], n: int = 14, fallback_pct: float = 0.0025) -> float:
    rs = ranges(candles, n)
    if rs:
        return mean(rs)
    close = safe_float(last(candles).get("close"), 0.0)
    return close * fallback_pct if close else 0.0


def slope(values: List[float]) -> float:
    vals = [safe_float(v) for v in values if v is not None]
    if len(vals) < 2:
        return 0.0
    return (vals[-1] - vals[0]) / max(1, len(vals) - 1)


def ema(values: List[float], period: int) -> Optional[float]:
    vals = [safe_float(v) for v in values if v is not None]
    if not vals:
        return None
    k = 2 / (period + 1)
    e = vals[0]
    for v in vals[1:]:
        e = v * k + e * (1 - k)
    return e


def percentile_position(value: float, low: float, high: float) -> float:
    if high <= low:
        return 50.0
    return clamp((value - low) / (high - low) * 100.0)
