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
class VWAPContextResult:
    vwap_state: str
    vwap_slope: str
    confidence: float
    data_quality: str
    decision_impact: str
    explanation: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class VWAPContextEngine:
    """VWAP acceptance/rejection/reclaim context from published candle/context rows."""

    def evaluate(self, rows: list[dict[str, Any]] | None = None, *, current_price: float | None = None) -> VWAPContextResult:
        rows = rows or []
        latest = rows[-1] if rows else {}
        prev = rows[-2] if len(rows) >= 2 else {}
        price = _sf(current_price, _sf(_get(latest, "close", "price", "ltp"), 0.0))
        vwap = _sf(_get(latest, "vwap", "session_vwap"), 0.0)
        prev_price = _sf(_get(prev, "close", "price", "ltp"), 0.0)
        prev_vwap = _sf(_get(prev, "vwap", "session_vwap"), 0.0)
        if not price or not vwap:
            return VWAPContextResult("INSUFFICIENT_DATA", "UNKNOWN", 0.0, "INSUFFICIENT", "NEUTRAL", ["VWAP not published; no VWAP context fabricated"])
        slope = "VWAP_RISING" if prev_vwap and vwap > prev_vwap else "VWAP_FALLING" if prev_vwap and vwap < prev_vwap else "VWAP_FLAT_OR_UNKNOWN"
        if prev_price and prev_vwap and prev_price < prev_vwap and price > vwap:
            state = "VWAP_RECLAIM"
            impact = "BOOST_BULLISH"
        elif prev_price and prev_vwap and prev_price > prev_vwap and price < vwap:
            state = "VWAP_LOSS"
            impact = "BOOST_BEARISH"
        elif price > vwap:
            state = "VWAP_ACCEPTANCE_ABOVE"
            impact = "BOOST_BULLISH"
        elif price < vwap:
            state = "VWAP_REJECTION_BELOW"
            impact = "BOOST_BEARISH"
        else:
            state = "AT_VWAP_BALANCE"
            impact = "WAIT"
        return VWAPContextResult(state, slope, 70.0 if "BOOST" in impact else 52.0, "OK", impact, [f"{state}; price={price}, vwap={vwap}, slope={slope}"])
