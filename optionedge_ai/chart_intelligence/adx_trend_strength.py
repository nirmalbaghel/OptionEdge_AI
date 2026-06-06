from __future__ import annotations
from typing import Any, Dict, List
from optionedge_ai.contracts.models import ChartPatternSignal
from .indicator_math import adx

class ADXTrendStrength:
    def analyze(self, timeframe:str, candles:List[Dict[str,Any]]) -> Dict[str,Any]:
        info=adx(candles); val=info.get('adx'); p=info.get('plus_di'); m=info.get('minus_di')
        direction='NEUTRAL'; strength='WEAK'; score=50.0; reasons=[]
        if val is not None:
            if val >= 25: strength='STRONG'; score=65.0
            if val >= 35: strength='VERY_STRONG'; score=75.0
            if p is not None and m is not None:
                direction='BULLISH' if p>m else 'BEARISH' if m>p else 'NEUTRAL'
                reasons.append(f'ADX {val:.1f} {strength}, +DI={p:.1f}, -DI={m:.1f}')
        return {**info,'direction':direction,'strength':strength,'score':score,'reasons':reasons}
    def signals(self,timeframe:str,candles:List[Dict[str,Any]])->List[ChartPatternSignal]:
        info=self.analyze(timeframe,candles)
        if info['direction']!='NEUTRAL' and info['strength'] in {'STRONG','VERY_STRONG'}:
            return [ChartPatternSignal('ADX Trend Strength','TECHNICAL_INDICATOR',timeframe,info['direction'],info['score'],candles[-1]['close'],None,None,reasons=info['reasons'],metadata=info)]
        return []
