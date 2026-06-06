from __future__ import annotations
from typing import Any, Dict, List
from optionedge_ai.contracts.models import ChartPatternSignal
from .indicator_math import atr, closes, rsi

class TrendExhaustionDetector:
    def analyze(self,timeframe:str,candles:List[Dict[str,Any]])->Dict[str,Any]:
        if len(candles)<20: return {'state':'UNKNOWN','score':0,'reasons':[]}
        cs=closes(candles); last=candles[-1]; body=abs(float(last['close'])-float(last['open'])); rng=max(float(last['high'])-float(last['low']),1e-9)
        upper=float(last['high'])-max(float(last['open']),float(last['close'])); lower=min(float(last['open']),float(last['close']))-float(last['low'])
        r=rsi(cs,14); a=atr(candles,14) or rng
        direction='NEUTRAL'; score=0.0; reasons=[]
        if r is not None and r>70 and upper>body*1.4 and rng>a*0.8:
            direction='BEARISH'; score=72; reasons.append('Possible bullish-trend exhaustion: high RSI with upper-wick rejection')
        elif r is not None and r<30 and lower>body*1.4 and rng>a*0.8:
            direction='BULLISH'; score=72; reasons.append('Possible bearish-trend exhaustion: low RSI with lower-wick rejection')
        return {'direction':direction,'score':score,'rsi':r,'body_ratio':round(body/rng,3),'reasons':reasons}
    def signals(self,timeframe:str,candles:List[Dict[str,Any]])->List[ChartPatternSignal]:
        info=self.analyze(timeframe,candles)
        if info['direction']!='NEUTRAL':
            return [ChartPatternSignal('Trend Exhaustion','PRICE_ACTION',timeframe,info['direction'],info['score'],candles[-1]['close'],None,None,reasons=info['reasons'],metadata=info)]
        return []
