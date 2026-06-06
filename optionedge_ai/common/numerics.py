from __future__ import annotations

import math
from statistics import mean, pstdev
from typing import Any, Iterable, List, Sequence


def safe_float(value: Any, default: float = 0.0) -> float:
    try:
        if value in (None, "", "None", "null"):
            return default
        x = float(value)
        return x if math.isfinite(x) else default
    except Exception:
        return default


def safe_int(value: Any, default: int = 0) -> int:
    try:
        if value in (None, "", "None", "null"):
            return default
        return int(float(value))
    except Exception:
        return default


def clamp(value: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, safe_float(value, lo)))


def pct(part: float, total: float) -> float:
    total = safe_float(total)
    return 0.0 if total == 0 else 100.0 * safe_float(part) / total


def rolling_mean(values: Sequence[float], window: int) -> List[float]:
    if window <= 1:
        return [safe_float(v) for v in values]
    out: List[float] = []
    vals = [safe_float(v) for v in values]
    for i in range(len(vals)):
        start = max(0, i - window + 1)
        chunk = vals[start:i + 1]
        out.append(sum(chunk) / len(chunk) if chunk else 0.0)
    return out


def ema(values: Sequence[float], period: int) -> List[float]:
    vals = [safe_float(v) for v in values]
    if not vals:
        return []
    period = max(1, int(period))
    alpha = 2.0 / (period + 1.0)
    out = [vals[0]]
    for v in vals[1:]:
        out.append(alpha * v + (1.0 - alpha) * out[-1])
    return out


def zscore(value: float, population: Sequence[float]) -> float:
    vals = [safe_float(v) for v in population if math.isfinite(safe_float(v, float('nan')))]
    if len(vals) < 2:
        return 0.0
    sd = pstdev(vals)
    return 0.0 if sd == 0 else (safe_float(value) - mean(vals)) / sd


def slope(values: Sequence[float], lookback: int = 20) -> float:
    vals = [safe_float(v) for v in values][-max(2, lookback):]
    n = len(vals)
    if n < 2:
        return 0.0
    xs = list(range(n))
    mx = sum(xs) / n
    my = sum(vals) / n
    den = sum((x - mx) ** 2 for x in xs)
    return 0.0 if den == 0 else sum((x - mx) * (y - my) for x, y in zip(xs, vals)) / den


def percentile_rank(value: float, population: Sequence[float]) -> float:
    vals = sorted(safe_float(v) for v in population)
    if not vals:
        return 0.0
    v = safe_float(value)
    count = sum(1 for x in vals if x <= v)
    return pct(count, len(vals))


def max_drawdown(equity: Sequence[float]) -> float:
    peak = None
    max_dd = 0.0
    for e in equity:
        e = safe_float(e)
        peak = e if peak is None else max(peak, e)
        max_dd = min(max_dd, e - peak)
    return max_dd
