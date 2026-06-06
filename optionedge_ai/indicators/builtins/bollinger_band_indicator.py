from __future__ import annotations
from typing import Any, Iterable, List
from optionedge_ai.common.numerics import clamp, ema, rolling_mean, safe_float
from optionedge_ai.scanner.scan_models import Candle
from optionedge_ai.indicators.registry.indicator_contract import IndicatorSignal

from statistics import mean, pstdev

class BollingerBandIndicator:
    name = "bollinger_band"
    def __init__(self, period:int=20, stdev:float=2.0): self.period=period; self.stdev=stdev
    def compute(self, instrument: str, timeframe: str, candles: Iterable[Any], **context: Any) -> IndicatorSignal:
        cs=[Candle.from_any(c) for c in candles]; closes=[c.close for c in cs]
        if len(closes)<self.period: return IndicatorSignal(self.name,instrument,timeframe,"NEUTRAL")
        vals=closes[-self.period:]; mid=mean(vals); sd=pstdev(vals); upper=mid+self.stdev*sd; lower=mid-self.stdev*sd; close=closes[-1]
        pos=(close-lower)/max(upper-lower,1e-9)
        direction="BULLISH" if pos>0.8 else "BEARISH" if pos<0.2 else "NEUTRAL"
        score=(pos-0.5)*140
        return IndicatorSignal(self.name,instrument,timeframe,direction,value=round(pos,3),score=round(score,2),confidence=clamp(abs(score)),reasons=[f"BB position={round(pos,3)}"],metadata={"upper":upper,"mid":mid,"lower":lower})
