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
class OpeningRangeContextResult:
    opening_range_status: str
    gap_playbook: str
    or_high: float
    or_low: float
    data_quality: str
    decision_impact: str
    explanation: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class OpeningRangePlaybookEngine:
    """Opening range/gap playbook from published OR/gap fields."""

    def __init__(self, minutes: int = 15) -> None:
        self.minutes = minutes

    def evaluate(self, rows: list[dict[str, Any]] | None = None, *, current_price: float | None = None) -> OpeningRangeContextResult:
        rows = rows or []
        latest = rows[-1] if rows else {}
        price = _sf(current_price, _sf(_get(latest, "close", "price", "ltp"), 0.0))
        oh = _sf(_get(latest, "orb_high", "or_high", "opening_range_high"), 0.0)
        ol = _sf(_get(latest, "orb_low", "or_low", "opening_range_low"), 0.0)
        gap_type = str(_get(latest, "gap_type", "gap", default="")).upper()
        if not price or not oh or not ol:
            return OpeningRangeContextResult("INSUFFICIENT_DATA", "UNKNOWN", oh, ol, "INSUFFICIENT", "NEUTRAL", ["Opening range high/low not published; no ORB context fabricated"])
        if price > oh:
            status = "OR_BREAKOUT"
            impact = "BOOST_BULLISH"
        elif price < ol:
            status = "OR_BREAKDOWN"
            impact = "BOOST_BEARISH"
        elif abs(price - oh) / max(price, 1.0) * 100 <= 0.08:
            status = "OR_RETEST_HIGH"
            impact = "WAIT"
        elif abs(price - ol) / max(price, 1.0) * 100 <= 0.08:
            status = "OR_RETEST_LOW"
            impact = "WAIT"
        else:
            status = "INSIDE_OR"
            impact = "WAIT"
        if "UP" in gap_type and status in {"OR_BREAKOUT", "INSIDE_OR", "OR_RETEST_HIGH"}:
            playbook = "GAP_HOLD"
        elif "UP" in gap_type and status == "OR_BREAKDOWN":
            playbook = "GAP_FADE"
        elif "DOWN" in gap_type and status in {"OR_BREAKDOWN", "INSIDE_OR", "OR_RETEST_LOW"}:
            playbook = "GAP_HOLD"
        elif "DOWN" in gap_type and status == "OR_BREAKOUT":
            playbook = "GAP_FADE"
        else:
            playbook = "ORB_PLAYBOOK"
        return OpeningRangeContextResult(status, playbook, oh, ol, "OK", impact, [f"{status} using OR {self.minutes}m high={oh}, low={ol}; playbook={playbook}"])
