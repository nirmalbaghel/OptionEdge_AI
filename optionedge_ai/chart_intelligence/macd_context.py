from __future__ import annotations
from typing import Any, Dict, List
from optionedge_ai.contracts.models import ChartPatternSignal
from .indicator_math import closes, macd

class MACDContext:
    def analyze(self, timeframe:str, candles:List[Dict[str,Any]]) -> Dict[str,Any]:
        m=macd(closes(candles)); hist=m.get('histogram')
        direction='NEUTRAL'; score=50.0; reasons=[]
        if hist is not None:
            if hist > 0: direction='BULLISH'; score=min(70.0,55.0+abs(hist)*10); reasons.append('MACD histogram positive')
            elif hist < 0: direction='BEARISH'; score=min(70.0,55.0+abs(hist)*10); reasons.append('MACD histogram negative')
        return {**m,'direction':direction,'score':score,'reasons':reasons}
    def signals(self,timeframe:str,candles:List[Dict[str,Any]])->List[ChartPatternSignal]:
        info=self.analyze(timeframe,candles)
        if info['direction']!='NEUTRAL':
            return [ChartPatternSignal('MACD Momentum Context','TECHNICAL_INDICATOR',timeframe,info['direction'],info['score'],candles[-1]['close'],None,None,reasons=info['reasons'],metadata=info)]
        return []
