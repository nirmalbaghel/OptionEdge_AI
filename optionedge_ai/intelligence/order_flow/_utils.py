from __future__ import annotations
from typing import Any

def sf(v: Any, d: float = 0.0) -> float:
    try:
        if v in (None, "", "None", "null"):
            return d
        return float(v)
    except Exception:
        return d

def get(row: dict[str, Any], *keys: str, default: Any = None) -> Any:
    for k in keys:
        v = row.get(k)
        if v not in (None, "", "None", "null"):
            return v
    return default

def avg(values: list[float]) -> float:
    vals = [v for v in values if v > 0]
    return sum(vals) / len(vals) if vals else 0.0

def body(row: dict[str, Any]) -> float:
    return abs(sf(get(row, "close")) - sf(get(row, "open")))

def rng(row: dict[str, Any]) -> float:
    return max(sf(get(row, "high")) - sf(get(row, "low")), 0.0)

def close_location(row: dict[str, Any]) -> float:
    r = rng(row)
    if r <= 0:
        return 0.5
    return (sf(get(row, "close")) - sf(get(row, "low"))) / r
