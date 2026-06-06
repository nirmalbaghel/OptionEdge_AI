from __future__ import annotations
from typing import Any, Dict, List
class VWAPConfirmationEngine:
    def analyze(self, candles: List[Dict[str, Any]]) -> Dict[str, Any]:
        if not candles: return {'vwap':None,'score':50.0,'state':'UNKNOWN','confirmed':False}
        num=den=0.0
        for c in candles:
            typ=(float(c['high'])+float(c['low'])+float(c['close']))/3
            vol=float(c.get('volume') or 1.0)
            num+=typ*vol; den+=vol
        vwap=num/den if den else float(candles[-1]['close'])
        close=float(candles[-1]['close']); prev=float(candles[-2]['close']) if len(candles)>1 else close
        state='ABOVE_VWAP' if close>vwap else 'BELOW_VWAP'
        if prev<vwap and close>vwap: state='VWAP_RECLAIM'
        if prev>vwap and close<vwap: state='VWAP_REJECTION'
        dist=(close-vwap)/vwap*100 if vwap else 0
        score=max(0,min(100,50+dist*8))
        return {'vwap':round(vwap,2),'score':round(score,2),'state':state,'confirmed':state in {'VWAP_RECLAIM','VWAP_REJECTION'} or abs(dist)>0.08,'distance_pct':round(dist,3)}
