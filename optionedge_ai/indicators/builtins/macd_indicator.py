from __future__ import annotations
from typing import Any, Iterable, List
from optionedge_ai.common.numerics import clamp, ema, rolling_mean, safe_float
from optionedge_ai.scanner.scan_models import Candle
from optionedge_ai.indicators.registry.indicator_contract import IndicatorSignal


class MACDIndicator:
    name = "macd"
    def compute(self, instrument: str, timeframe: str, candles: Iterable[Any], **context: Any) -> IndicatorSignal:
        cs=[Candle.from_any(c) for c in candles]; closes=[c.close for c in cs]
        if len(closes)<35: return IndicatorSignal(self.name,instrument,timeframe,"NEUTRAL")
        e12=ema(closes,12); e26=ema(closes,26); macd=[a-b for a,b in zip(e12[-len(e26):],e26)]
        sig=ema(macd,9); hist=macd[-1]-sig[-1]
        direction="BULLISH" if hist>0 and macd[-1]>sig[-1] else "BEARISH" if hist<0 and macd[-1]<sig[-1] else "NEUTRAL"
        norm=hist/max(abs(closes[-1]),1)*10000
        score=clamp(abs(norm)*8+20,0,100)*(1 if direction=="BULLISH" else -1 if direction=="BEARISH" else 0)
        return IndicatorSignal(self.name,instrument,timeframe,direction,value=round(hist,4),score=round(score,2),confidence=clamp(abs(score)),reasons=[f"MACD hist={round(hist,4)}"],metadata={"macd":macd[-1],"signal":sig[-1]})
