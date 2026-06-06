from __future__ import annotations

from typing import Any


def _sf(v: Any, d: float = 0.0) -> float:
    try:
        if v in (None, "", "None", "null"):
            return d
        return float(v)
    except Exception:
        return d


class MarketParticipationScoreEngine:
    """Separates fresh participation from covering/unwinding pressure."""

    def score(self, *, price_delta: float, ce_oi_pct: float, pe_oi_pct: float, call_writing: float, put_writing: float, call_short_covering: str, put_short_covering: str) -> dict[str, Any]:
        bullish = bearish = 0.0
        labels: list[str] = []
        if price_delta > 0 and ce_oi_pct > 0:
            bullish += min(35.0, ce_oi_pct * 5.0); labels.append("LONG_BUILDUP")
        if price_delta < 0 and pe_oi_pct > 0:
            bearish += min(35.0, pe_oi_pct * 5.0); labels.append("SHORT_BUILDUP")
        if put_writing > 35:
            bullish += min(28.0, put_writing * 0.32); labels.append("PUT_WRITING")
        if call_writing > 35:
            bearish += min(28.0, call_writing * 0.32); labels.append("CALL_WRITING")
        if call_short_covering == "ACTIVE":
            bullish += 14.0; labels.append("CALL_SHORT_COVERING")
        if put_short_covering == "ACTIVE":
            bearish += 14.0; labels.append("PUT_SHORT_COVERING")
        fresh_participation = "BULLISH" if bullish - bearish > 12 else "BEARISH" if bearish - bullish > 12 else "CONFLICT_OR_WEAK"
        return {"bullish_score": round(bullish, 2), "bearish_score": round(bearish, 2), "fresh_participation": fresh_participation, "labels": labels}
