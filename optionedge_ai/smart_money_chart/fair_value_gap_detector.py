from __future__ import annotations
from typing import Any, Dict, List

class FairValueGapDetector:
    def detect(self,timeframe:str,candles:List[Dict[str,Any]])->List[Dict[str,Any]]:
        gaps=[]
        for i in range(2,len(candles)):
            a,b,c=candles[i-2],candles[i-1],candles[i]
            if float(c['low'])>float(a['high']):
                gaps.append({'type':'BULLISH_FVG','timeframe':timeframe,'low':float(a['high']),'high':float(c['low']),'confidence':64,'index':i,'reason':'Three-candle bullish imbalance'})
            if float(c['high'])<float(a['low']):
                gaps.append({'type':'BEARISH_FVG','timeframe':timeframe,'low':float(c['high']),'high':float(a['low']),'confidence':64,'index':i,'reason':'Three-candle bearish imbalance'})
        return gaps[-8:]
