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
class CPRContextResult:
    cpr_state: str
    cpr_width_type: str
    cpr_breakout_status: str
    confidence: float
    data_quality: str
    decision_impact: str
    explanation: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class CPRContextEngine:
    """Decision-grade CPR context using already-published CPR rows only."""

    def __init__(self, *, narrow_pct: float = 0.15, wide_pct: float = 0.45) -> None:
        self.narrow_pct = narrow_pct
        self.wide_pct = wide_pct

    def evaluate(self, rows: list[dict[str, Any]] | None = None, *, current_price: float | None = None) -> CPRContextResult:
        rows = rows or []
        latest = rows[-1] if rows else {}
        price = _sf(current_price, _sf(_get(latest, "close", "price", "ltp"), 0.0))
        top = _sf(_get(latest, "cpr_top", "tc", "top_cpr"), 0.0)
        bottom = _sf(_get(latest, "cpr_bottom", "bc", "bottom_cpr"), 0.0)
        pivot = _sf(_get(latest, "pivot", "cpr_pivot", "pp"), 0.0)
        prev_touched = str(_get(latest, "cpr_touched", "touched_cpr", default="")).upper() in {"YES", "TRUE", "1"}
        if not price or not top or not bottom:
            return CPRContextResult("INSUFFICIENT_DATA", "UNKNOWN", "UNKNOWN", 0.0, "INSUFFICIENT", "NEUTRAL", ["CPR top/bottom not published; no CPR context fabricated"])
        width_pct = abs(top - bottom) / max(price, 1.0) * 100.0
        if width_pct <= self.narrow_pct:
            width = "NARROW_CPR"
        elif width_pct >= self.wide_pct:
            width = "WIDE_CPR"
        else:
            width = "NORMAL_CPR"
        if price > top:
            state = "ABOVE_CPR"
            breakout = "CPR_BREAKOUT"
            impact = "BOOST_BULLISH"
        elif price < bottom:
            state = "BELOW_CPR"
            breakout = "CPR_BREAKDOWN"
            impact = "BOOST_BEARISH"
        else:
            state = "INSIDE_CPR"
            breakout = "CPR_REJECTION_OR_BALANCE"
            impact = "WAIT"
        virgin = "VIRGIN_CPR" if not prev_touched and latest.get("cpr_touched") is not None else ""
        expl = [f"{state} with {width}; width_pct={width_pct:.3f}"]
        if virgin:
            expl.append("Virgin CPR marker present from published context")
        if pivot:
            expl.append(f"Published CPR pivot={pivot}")
        conf = 72.0 if state != "INSIDE_CPR" else 56.0
        return CPRContextResult(state, width, breakout, conf, "OK", impact, expl)
