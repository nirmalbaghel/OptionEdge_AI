from __future__ import annotations
from dataclasses import asdict, dataclass
from typing import Any


def _sf(v: Any, d: float = 0.0) -> float:
    try:
        if v in (None, "", "None", "null"):
            return d
        return float(v)
    except Exception:
        return d


def _get(row: dict[str, Any], *keys: str, default: Any = None) -> Any:
    for k in keys:
        v = row.get(k)
        if v not in (None, "", "None", "null"):
            return v
    return default


@dataclass
class PivotContextResult:
    pivot_context: str
    nearest_pivot: str
    distance_pct: float
    target_reference: str
    stop_reference: str
    data_quality: str
    decision_impact: str
    explanation: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class PivotContextEngine:
    """Uses published pivot fields as confluence/target/SL context, never standalone entry."""

    def evaluate(self, rows: list[dict[str, Any]] | None = None, *, current_price: float | None = None) -> PivotContextResult:
        rows = rows or []
        latest = rows[-1] if rows else {}
        price = _sf(current_price, _sf(_get(latest, "close", "price", "ltp"), 0.0))
        levels = {
            "R2": _sf(_get(latest, "r2", "pivot_r2"), 0.0),
            "R1": _sf(_get(latest, "r1", "pivot_r1"), 0.0),
            "PIVOT": _sf(_get(latest, "pivot", "pp", "central_pivot"), 0.0),
            "S1": _sf(_get(latest, "s1", "pivot_s1"), 0.0),
            "S2": _sf(_get(latest, "s2", "pivot_s2"), 0.0),
        }
        levels = {k: v for k, v in levels.items() if v > 0}
        if not price or not levels:
            return PivotContextResult("INSUFFICIENT_DATA", "UNKNOWN", 0.0, "", "", "INSUFFICIENT", "NEUTRAL", ["Pivot levels not published; no pivot context fabricated"])
        nearest, nearest_price = min(levels.items(), key=lambda kv: abs(kv[1] - price))
        dist = abs(nearest_price - price) / max(price, 1.0) * 100.0
        above = [kv for kv in levels.items() if kv[1] > price]
        below = [kv for kv in levels.items() if kv[1] < price]
        target = min(above, key=lambda kv: kv[1])[0] if above else "NO_UPPER_PIVOT"
        stop = max(below, key=lambda kv: kv[1])[0] if below else "NO_LOWER_PIVOT"
        tight = dist < 0.08
        ctx = "NEAR_PIVOT_NO_CHASE" if tight else "PIVOT_CONFLUENCE"
        impact = "WAIT" if tight else "NEUTRAL"
        return PivotContextResult(ctx, nearest, round(dist, 4), target, stop, "OK", impact, [f"Nearest pivot {nearest} is {dist:.3f}% away; pivots used only as confluence/target/SL context"])
