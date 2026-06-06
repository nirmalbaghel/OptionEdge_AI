from __future__ import annotations
from typing import Any, Dict, List
from optionedge_ai.contracts.models import ChartPatternSignal
from .indicator_math import closes, ema, sma

class MovingAverageAlignment:
    """EMA/SMA alignment context for Level-1 technical chart intelligence."""
    def __init__(self, fast:int=20, mid:int=50, slow:int=200):
        self.fast=fast; self.mid=mid; self.slow=slow
    def analyze(self, timeframe:str, candles:List[Dict[str,Any]]) -> Dict[str,Any]:
        cs=closes(candles); last=cs[-1] if cs else 0.0
        e_fast=ema(cs,self.fast); e_mid=ema(cs,self.mid); e_slow=ema(cs,self.slow) or sma(cs,min(self.slow,len(cs)))
        state='NEUTRAL'; score=50.0; reasons=[]
        if e_fast and e_mid and e_slow:
            if last>e_fast>e_mid>e_slow:
                state='BULLISH_ALIGNMENT'; score=78.0; reasons.append('Price above EMA20 > EMA50 > long MA')
            elif last<e_fast<e_mid<e_slow:
                state='BEARISH_ALIGNMENT'; score=78.0; reasons.append('Price below EMA20 < EMA50 < long MA')
            elif last>e_fast and e_fast>e_mid:
                state='BULLISH_LEAN'; score=64.0; reasons.append('Short-term moving averages bullish')
            elif last<e_fast and e_fast<e_mid:
                state='BEARISH_LEAN'; score=64.0; reasons.append('Short-term moving averages bearish')
        return {'state':state,'score':score,'ema_fast':e_fast,'ema_mid':e_mid,'ma_slow':e_slow,'reasons':reasons}
    def signals(self, timeframe:str, candles:List[Dict[str,Any]]) -> List[ChartPatternSignal]:
        info=self.analyze(timeframe,candles); state=info['state']
        if state.startswith('BULLISH'):
            return [ChartPatternSignal('Moving Average Bullish Alignment','TECHNICAL_INDICATOR',timeframe,'BULLISH',info['score'], candles[-1]['close'], info.get('ema_fast'), None, reasons=info['reasons'], metadata=info)]
        if state.startswith('BEARISH'):
            return [ChartPatternSignal('Moving Average Bearish Alignment','TECHNICAL_INDICATOR',timeframe,'BEARISH',info['score'], candles[-1]['close'], info.get('ema_fast'), None, reasons=info['reasons'], metadata=info)]
        return []
