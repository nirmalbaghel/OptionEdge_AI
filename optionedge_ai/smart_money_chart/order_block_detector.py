from __future__ import annotations
from typing import Any, Dict, List

class OrderBlockDetector:
    def detect(self, timeframe:str, candles:List[Dict[str,Any]])->List[Dict[str,Any]]:
        out=[]
        if len(candles)<8: return out
        for i in range(max(1,len(candles)-30), len(candles)-2):
            c=candles[i]; n=candles[i+1]
            body=abs(float(c['close'])-float(c['open'])); nr=max(float(n['high'])-float(n['low']),1e-9)
            if float(c['close'])<float(c['open']) and float(n['close'])>float(n['open']) and nr>body*1.2:
                out.append({'type':'BULLISH_ORDER_BLOCK','timeframe':timeframe,'low':float(c['low']),'high':float(c['high']),'confidence':62,'index':i,'reason':'Last down candle before bullish displacement'})
            if float(c['close'])>float(c['open']) and float(n['close'])<float(n['open']) and nr>body*1.2:
                out.append({'type':'BEARISH_ORDER_BLOCK','timeframe':timeframe,'low':float(c['low']),'high':float(c['high']),'confidence':62,'index':i,'reason':'Last up candle before bearish displacement'})
        return sorted(out,key=lambda x:x['index'], reverse=True)[:5]
