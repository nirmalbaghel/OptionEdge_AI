from __future__ import annotations
import math, statistics
from typing import Any, Dict, List
from .models import RealizedImpliedSnapshot


def _num(v: Any, default: float = 0.0) -> float:
    try:
        return float(v if v not in (None, "") else default)
    except Exception:
        return default


class RealizedVsImpliedEngine:
    def realized_vol(self, mtf: Dict[str, List[Dict[str, Any]]] | None, fallback_closes: List[float] | None = None, periods_per_year: int = 252*375) -> float:
        candles = []
        if mtf:
            candles = mtf.get("1m") or mtf.get("3m") or mtf.get("5m") or []
        closes = [_num(c.get("close")) for c in candles if isinstance(c, dict) and _num(c.get("close")) > 0]
        if len(closes) < 5 and fallback_closes:
            closes = list(fallback_closes)
        rets = [math.log(closes[i] / closes[i-1]) for i in range(1, len(closes)) if closes[i] > 0 and closes[i-1] > 0]
        if len(rets) < 2:
            return 0.0
        return statistics.stdev(rets) * math.sqrt(periods_per_year)

    def evaluate(self, instrument: str, implied_vol: float, mtf: Dict[str, List[Dict[str, Any]]] | None = None, fallback_closes: List[float] | None = None) -> RealizedImpliedSnapshot:
        rv = self.realized_vol(mtf, fallback_closes)
        iv = float(implied_vol or 0.0)
        warnings = []
        if rv <= 0:
            warnings.append("REALIZED_VOL_UNAVAILABLE")
            rv = iv if iv > 0 else 0.0
        spread = iv - rv
        pct = (spread / rv * 100.0) if rv > 0 else 0.0
        if spread > 0.06:
            state = "IMPLIED_RICH_VS_REALIZED"
            rec = "Prefer defined-risk premium selling only if range/liquidity gates pass; avoid expensive naked buying."
        elif spread < -0.04:
            state = "IMPLIED_CHEAP_VS_REALIZED"
            rec = "Long-vol/debit structures can be considered if trend breakout and execution gates pass."
        else:
            state = "IMPLIED_REALIZED_BALANCED"
            rec = "No strong volatility edge; rely on regime and EV."
        return RealizedImpliedSnapshot(instrument, round(rv, 6), round(iv, 6), round(spread, 6), round(pct, 2), state, rec, warnings)
