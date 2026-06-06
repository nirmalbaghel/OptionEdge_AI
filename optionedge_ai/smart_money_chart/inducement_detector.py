from __future__ import annotations
from typing import Any, Dict, List

class InducementDetector:
    def detect(self,timeframe:str,candles:List[Dict[str,Any]])->List[Dict[str,Any]]:
        if len(candles)<15: return []
        out=[]; last=candles[-1]; prev=candles[-6:-1]
        high=max(float(c['high']) for c in prev); low=min(float(c['low']) for c in prev)
        if float(last['high'])>high and float(last['close'])<high:
            out.append({'type':'BUY_SIDE_INDUCEMENT','timeframe':timeframe,'direction':'BEARISH','confidence':66,'level':high,'reason':'Took short-term highs then closed back below'})
        if float(last['low'])<low and float(last['close'])>low:
            out.append({'type':'SELL_SIDE_INDUCEMENT','timeframe':timeframe,'direction':'BULLISH','confidence':66,'level':low,'reason':'Took short-term lows then closed back above'})
        return out
