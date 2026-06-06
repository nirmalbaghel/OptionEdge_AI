from __future__ import annotations
from typing import Any, Iterable, List
from optionedge_ai.common.numerics import clamp, ema, rolling_mean, safe_float
from optionedge_ai.scanner.scan_models import Candle
from optionedge_ai.indicators.registry.indicator_contract import IndicatorSignal


class VWAPIndicator:
    name = "vwap"
    def compute(self, instrument: str, timeframe: str, candles: Iterable[Any], **context: Any) -> IndicatorSignal:
        cs=[Candle.from_any(c) for c in candles]
        if not cs: return IndicatorSignal(self.name,instrument,timeframe,"NEUTRAL")
        pv=sum(((c.high+c.low+c.close)/3)*max(c.volume,1) for c in cs); vol=sum(max(c.volume,1) for c in cs)
        vwap=pv/max(vol,1); close=cs[-1].close; dist=(close-vwap)/max(abs(close),1)*100
        direction="BULLISH" if close>vwap else "BEARISH" if close<vwap else "NEUTRAL"
        score=clamp(30+abs(dist)*18)*(1 if direction=="BULLISH" else -1 if direction=="BEARISH" else 0)
        return IndicatorSignal(self.name,instrument,timeframe,direction,value=round(vwap,2),score=round(score,2),confidence=clamp(abs(score)),reasons=[f"close {round(close,2)} vs VWAP {round(vwap,2)}"],metadata={"distance_pct":dist})
