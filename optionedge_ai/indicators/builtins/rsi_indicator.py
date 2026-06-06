from __future__ import annotations
from typing import Any, Iterable, List
from optionedge_ai.common.numerics import clamp, ema, rolling_mean, safe_float
from optionedge_ai.scanner.scan_models import Candle
from optionedge_ai.indicators.registry.indicator_contract import IndicatorSignal


class RSIIndicator:
    name = "rsi"
    def __init__(self, period: int = 14): self.period = period
    def compute(self, instrument: str, timeframe: str, candles: Iterable[Any], **context: Any) -> IndicatorSignal:
        cs=[Candle.from_any(c) for c in candles]; closes=[c.close for c in cs]
        if len(closes)<self.period+1: return IndicatorSignal(self.name,instrument,timeframe,"NEUTRAL")
        gains=[]; losses=[]
        for a,b in zip(closes[-self.period-1:-1], closes[-self.period:]):
            diff=b-a; gains.append(max(diff,0)); losses.append(abs(min(diff,0)))
        avg_gain=sum(gains)/self.period; avg_loss=sum(losses)/self.period
        rsi=100.0 if avg_loss==0 else 100 - (100/(1+(avg_gain/avg_loss)))
        direction="BULLISH" if rsi>55 else "BEARISH" if rsi<45 else "NEUTRAL"
        conf=clamp(abs(rsi-50)*2)
        score=(rsi-50)*2
        return IndicatorSignal(self.name,instrument,timeframe,direction,value=round(rsi,2),score=round(score,2),confidence=conf,reasons=[f"RSI={round(rsi,2)}"],metadata={"period":self.period})
