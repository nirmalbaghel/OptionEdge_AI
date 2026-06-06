from __future__ import annotations
from typing import Any, Dict, List

class ChochMssDetector:
    def detect(self,timeframe:str,candles:List[Dict[str,Any]])->List[Dict[str,Any]]:
        if len(candles)<12: return []
        recent=candles[-8:-1]; last=candles[-1]
        prev_high=max(float(c['high']) for c in recent); prev_low=min(float(c['low']) for c in recent); close=float(last['close'])
        events=[]
        if close>prev_high:
            events.append({'type':'BULLISH_MSS','timeframe':timeframe,'level':prev_high,'confidence':76,'direction':'BULLISH','reason':'Close broke above recent structure high'})
        if close<prev_low:
            events.append({'type':'BEARISH_MSS','timeframe':timeframe,'level':prev_low,'confidence':76,'direction':'BEARISH','reason':'Close broke below recent structure low'})
        # CHoCH: last close flips over/under two previous swing zones.
        if len(candles)>=20:
            older=candles[-20:-8]
            oh=max(float(c['high']) for c in older); ol=min(float(c['low']) for c in older)
            if close>oh and prev_low<ol:
                events.append({'type':'BULLISH_CHOCH','timeframe':timeframe,'level':oh,'confidence':73,'direction':'BULLISH','reason':'Change of character from lower sweep to bullish break'})
            if close<ol and prev_high>oh:
                events.append({'type':'BEARISH_CHOCH','timeframe':timeframe,'level':ol,'confidence':73,'direction':'BEARISH','reason':'Change of character from upper sweep to bearish break'})
        return events
