from __future__ import annotations

from dataclasses import asdict
from datetime import date, datetime
from typing import Any


def sf(v: Any, default: float = 0.0) -> float:
    try:
        if v in (None, "", "None", "null", "UNKNOWN"):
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


def days_to_expiry(expiry: Any) -> int | None:
    if expiry in (None, "", "UNKNOWN"):
        return None
    try:
        if isinstance(expiry, datetime):
            exp = expiry.date()
        elif isinstance(expiry, date):
            exp = expiry
        else:
            exp = datetime.fromisoformat(str(expiry)[:10]).date()
        return (exp - date.today()).days
    except Exception:
        return None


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
