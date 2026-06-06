from __future__ import annotations

from dataclasses import asdict
from typing import Any


def sf(v: Any, default: float = 0.0) -> float:
    try:
        if v in (None, "", "None", "null", "UNKNOWN", "UNPUBLISHED", "INSUFFICIENT"):
            return default
        return float(v)
    except Exception:
        return default


def first(*objs: Any, names: tuple[str, ...], default: Any = None) -> Any:
    for obj in objs:
        if obj is None:
            continue
        if isinstance(obj, dict):
            for n in names:
                v = obj.get(n)
                if v not in (None, "", "None", "null"):
                    return v
        else:
            for n in names:
                if hasattr(obj, n):
                    v = getattr(obj, n)
                    if v not in (None, "", "None", "null"):
                        return v
    return default


def upper(v: Any, default: str = "UNKNOWN") -> str:
    if v in (None, "", "None", "null"):
        return default
    return str(v).upper()


def clamp(v: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, float(v)))


def pct_distance(a: float, b: float) -> float:
    if a <= 0 or b <= 0:
        return 0.0
    return abs(a - b) / max(abs(a), 1.0) * 100.0


def to_dict(obj: Any) -> dict[str, Any]:
    if obj is None:
        return {}
    if isinstance(obj, dict):
        return obj
    if hasattr(obj, "to_dict"):
        return obj.to_dict()
    try:
        return asdict(obj)
    except Exception:
        return getattr(obj, "__dict__", {}) or {}


def impact_pressure(impact: Any) -> float:
    i = upper(impact, "NEUTRAL")
    if i == "BLOCK":
        return 38.0
    if i in {"WAIT", "EXIT_ESCALATE"}:
        return 24.0
    if i == "REDUCE":
        return 15.0
    if i == "BOOST":
        return -10.0
    return 0.0
