from __future__ import annotations
from typing import Any, Dict, List

class StopHuntDetector:
    def detect(self,timeframe:str,candles:List[Dict[str,Any]])->List[Dict[str,Any]]:
        if len(candles)<12: return []
        prev=candles[-11:-1]; last=candles[-1]
        ph=max(float(c['high']) for c in prev); pl=min(float(c['low']) for c in prev)
        events=[]
        if float(last['high'])>ph and float(last['close'])<ph:
            events.append({'type':'BUY_SIDE_STOP_HUNT','timeframe':timeframe,'direction':'BEARISH','confidence':72,'level':ph,'reason':'Swept buy-side stops and closed below pool'})
        if float(last['low'])<pl and float(last['close'])>pl:
            events.append({'type':'SELL_SIDE_STOP_HUNT','timeframe':timeframe,'direction':'BULLISH','confidence':72,'level':pl,'reason':'Swept sell-side stops and closed above pool'})
        return events
