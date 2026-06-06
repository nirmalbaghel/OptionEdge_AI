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
class MarketProfileContextResult:
    market_profile_state: str
    poc_vah_val_context: str
    data_quality: str
    decision_impact: str
    explanation: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class MarketProfileContextEngine:
    """POC/VAH/VAL acceptance/rejection from already published profile rows."""

    def evaluate(self, rows: list[dict[str, Any]] | None = None, *, current_price: float | None = None) -> MarketProfileContextResult:
        rows = rows or []
        latest = rows[-1] if rows else {}
        price = _sf(current_price, _sf(_get(latest, "close", "price", "ltp"), 0.0))
        poc = _sf(_get(latest, "poc", "profile_poc"), 0.0)
        vah = _sf(_get(latest, "vah", "profile_vah"), 0.0)
        val = _sf(_get(latest, "val", "profile_val"), 0.0)
        if not price or not (poc and vah and val):
            return MarketProfileContextResult("INSUFFICIENT_DATA", "UNKNOWN", "INSUFFICIENT", "NEUTRAL", ["POC/VAH/VAL not published; no market profile context fabricated"])
        if price > vah:
            state = "VALUE_AREA_BREAKOUT_ACCEPTANCE"
            impact = "BOOST_BULLISH"
        elif price < val:
            state = "VALUE_AREA_BREAKDOWN_ACCEPTANCE"
            impact = "BOOST_BEARISH"
        elif abs(price - poc) / max(price, 1.0) * 100 <= 0.10:
            state = "POC_MAGNET_BALANCE"
            impact = "WAIT"
        else:
            state = "INSIDE_VALUE_AREA"
            impact = "NEUTRAL"
        ctx = f"POC={poc}, VAH={vah}, VAL={val}"
        return MarketProfileContextResult(state, ctx, "OK", impact, [f"{state}; {ctx}"])
