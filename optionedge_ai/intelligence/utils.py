from __future__ import annotations

from typing import Any, Iterable, List


def safe_float(value: Any, default: float = 0.0) -> float:
    try:
        if value in (None, "", "None", "null"):
            return default
        return float(value)
    except Exception:
        return default


def clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, float(value)))


def enum_value(value: Any, default: str = "UNKNOWN") -> str:
    if value is None:
        return default
    return str(getattr(value, "value", value))


def last_candles(candles: Any, n: int = 20) -> List[dict]:
    if not candles:
        return []
    try:
        return list(candles)[-n:]
    except Exception:
        return []


def candle_field(candle: Any, field: str, default: float = 0.0) -> float:
    if isinstance(candle, dict):
        return safe_float(candle.get(field), default)
    return safe_float(getattr(candle, field, default), default)


def pct_change(a: float, b: float) -> float:
    if not a:
        return 0.0
    return (b - a) / abs(a) * 100.0


def unique_reasons(*groups: Iterable[str]) -> List[str]:
    out: List[str] = []
    seen = set()
    for g in groups:
        for item in g or []:
            if not item:
                continue
            text = str(item)
            if text not in seen:
                seen.add(text)
                out.append(text)
    return out
