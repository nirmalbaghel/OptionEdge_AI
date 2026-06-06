from __future__ import annotations
from typing import Any, Dict, List
from optionedge_ai.contracts.models import ChartPatternSignal
from .indicator_math import atr

class ImpulsePullbackClassifier:
    def analyze(self,timeframe:str,candles:List[Dict[str,Any]])->Dict[str,Any]:
        if len(candles)<8: return {'phase':'UNKNOWN','direction':'NEUTRAL','score':0,'reasons':[]}
        a=atr(candles,14) or max(float(candles[-1]['high'])-float(candles[-1]['low']),1e-9)
        last3=candles[-3:]; move=sum(float(c['close'])-float(c['open']) for c in last3)
        rng=sum(float(c['high'])-float(c['low']) for c in last3)
        direction='BULLISH' if move>0 else 'BEARISH' if move<0 else 'NEUTRAL'
        phase='BALANCED'; score=50; reasons=[]
        if abs(move) > 1.2*a:
            phase='IMPULSE'; score=72; reasons.append(f'{direction} impulse move detected')
        elif rng < 1.6*a and abs(move) < 0.45*a:
            phase='COMPRESSION'; score=58; reasons.append('Compression / pullback phase detected')
        elif abs(move) < 0.8*a:
            phase='PULLBACK'; score=60; reasons.append('Controlled pullback phase detected')
        return {'phase':phase,'direction':direction,'score':score,'reasons':reasons}
    def signals(self,timeframe:str,candles:List[Dict[str,Any]])->List[ChartPatternSignal]:
        info=self.analyze(timeframe,candles)
        if info['phase'] in {'IMPULSE','PULLBACK','COMPRESSION'} and info['direction']!='NEUTRAL':
            return [ChartPatternSignal(f"{info['phase'].title()} Phase",'PRICE_ACTION',timeframe,info['direction'],info['score'],candles[-1]['close'],None,None,reasons=info['reasons'],metadata=info)]
        return []
