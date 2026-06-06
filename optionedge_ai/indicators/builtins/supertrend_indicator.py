from __future__ import annotations
from typing import Any, Iterable, List
from optionedge_ai.common.numerics import clamp, ema, rolling_mean, safe_float
from optionedge_ai.scanner.scan_models import Candle
from optionedge_ai.indicators.registry.indicator_contract import IndicatorSignal


class SupertrendIndicator:
    name = "supertrend"
    def __init__(self, period:int=10, multiplier:float=3.0): self.period=period; self.multiplier=multiplier
    def compute(self, instrument: str, timeframe: str, candles: Iterable[Any], **context: Any) -> IndicatorSignal:
        cs=[Candle.from_any(c) for c in candles]
        if len(cs)<self.period+2: return IndicatorSignal(self.name,instrument,timeframe,"NEUTRAL")
        trs=[]
        for i,c in enumerate(cs):
            prev=cs[i-1].close if i else c.close
            trs.append(max(c.high-c.low, abs(c.high-prev), abs(c.low-prev)))
        atr=rolling_mean(trs,self.period)[-1]
        hl2=(cs[-1].high+cs[-1].low)/2; upper=hl2+self.multiplier*atr; lower=hl2-self.multiplier*atr
        close=cs[-1].close; direction="BULLISH" if close>lower and cs[-2].close<=lower else "BEARISH" if close<upper and cs[-2].close>=upper else ("BULLISH" if close>hl2 else "BEARISH")
        score=68 if direction=="BULLISH" else -68
        return IndicatorSignal(self.name,instrument,timeframe,direction,value=round(lower if direction=="BULLISH" else upper,2),score=score,confidence=68,reasons=[f"Supertrend proxy ATR={round(atr,2)}"],metadata={"atr":atr,"upper_band":upper,"lower_band":lower})
