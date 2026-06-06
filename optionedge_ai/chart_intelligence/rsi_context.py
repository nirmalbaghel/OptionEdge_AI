from __future__ import annotations
from typing import Any, Dict, List
from optionedge_ai.contracts.models import ChartPatternSignal
from .indicator_math import closes, rsi

class RSIContext:
    def __init__(self, period:int=14): self.period=period
    def analyze(self, timeframe:str, candles:List[Dict[str,Any]]) -> Dict[str,Any]:
        val=rsi(closes(candles), self.period)
        state='NEUTRAL'; direction='NEUTRAL'; score=50.0; reasons=[]
        if val is not None:
            if val >= 72: state='OVERBOUGHT'; direction='BEARISH'; score=58; reasons.append(f'RSI overbought {val:.1f}; watch exhaustion/reversal')
            elif val <= 28: state='OVERSOLD'; direction='BULLISH'; score=58; reasons.append(f'RSI oversold {val:.1f}; watch bounce/reversal')
            elif val >= 58: state='BULLISH_MOMENTUM'; direction='BULLISH'; score=62; reasons.append(f'RSI bullish momentum {val:.1f}')
            elif val <= 42: state='BEARISH_MOMENTUM'; direction='BEARISH'; score=62; reasons.append(f'RSI bearish momentum {val:.1f}')
        return {'rsi':val,'state':state,'direction':direction,'score':score,'reasons':reasons}
    def signals(self, timeframe:str, candles:List[Dict[str,Any]]) -> List[ChartPatternSignal]:
        info=self.analyze(timeframe,candles)
        if info['direction'] != 'NEUTRAL':
            return [ChartPatternSignal('RSI Context','TECHNICAL_INDICATOR',timeframe,info['direction'],info['score'],candles[-1]['close'],None,None,reasons=info['reasons'],metadata=info)]
        return []
