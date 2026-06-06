from __future__ import annotations
from typing import Any, Iterable, List
from optionedge_ai.common.numerics import clamp, ema, rolling_mean, safe_float
from optionedge_ai.scanner.scan_models import Candle
from optionedge_ai.indicators.registry.indicator_contract import IndicatorSignal


class EMAIndicator:
    name = "ema"
    def __init__(self, fast:int=9, mid:int=21, slow:int=50): self.fast=fast; self.mid=mid; self.slow=slow
    def compute(self, instrument: str, timeframe: str, candles: Iterable[Any], **context: Any) -> IndicatorSignal:
        cs=[Candle.from_any(c) for c in candles]; closes=[c.close for c in cs]
        if len(closes)<self.slow: return IndicatorSignal(self.name,instrument,timeframe,"NEUTRAL")
        ef,em,es=ema(closes,self.fast),ema(closes,self.mid),ema(closes,self.slow)
        bull=ef[-1]>em[-1]>es[-1]; bear=ef[-1]<em[-1]<es[-1]
        direction="BULLISH" if bull else "BEARISH" if bear else "NEUTRAL"
        sep=abs(ef[-1]-es[-1])/max(abs(closes[-1]),1)*10000
        score=clamp(35+sep*5)*(1 if bull else -1 if bear else 0)
        return IndicatorSignal(self.name,instrument,timeframe,direction,value=round(ef[-1],2),score=round(score,2),confidence=clamp(abs(score)),reasons=[f"EMA stack {round(ef[-1],2)}/{round(em[-1],2)}/{round(es[-1],2)}"],metadata={"ema_fast":ef[-1],"ema_mid":em[-1],"ema_slow":es[-1]})
