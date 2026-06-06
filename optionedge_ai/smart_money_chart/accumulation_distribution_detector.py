from __future__ import annotations
from typing import Any, Dict, List

class AccumulationDistributionDetector:
    def detect(self,timeframe:str,candles:List[Dict[str,Any]])->Dict[str,Any]:
        look=candles[-30:] if len(candles)>30 else candles
        if len(look)<10: return {'state':'UNKNOWN','score':50,'reasons':[]}
        hi=max(float(c['high']) for c in look); lo=min(float(c['low']) for c in look); close=float(look[-1]['close'])
        rng=max(hi-lo,1e-9); pos=(close-lo)/rng
        bodies=[float(c['close'])-float(c['open']) for c in look]
        bias=sum(bodies)
        state='RANGE_BALANCE'; score=50; reasons=[]
        if rng/max(close,1e-9)<0.012 and bias>0: state='ACCUMULATION'; score=62; reasons.append('Tight range with positive close pressure')
        elif rng/max(close,1e-9)<0.012 and bias<0: state='DISTRIBUTION'; score=62; reasons.append('Tight range with negative close pressure')
        elif pos>0.75 and bias<0: state='DISTRIBUTION_RISK'; score=58; reasons.append('Price near range high with weak body pressure')
        elif pos<0.25 and bias>0: state='ACCUMULATION_RISK'; score=58; reasons.append('Price near range low with positive body pressure')
        return {'state':state,'score':score,'range_high':hi,'range_low':lo,'position':round(pos,3),'reasons':reasons}
