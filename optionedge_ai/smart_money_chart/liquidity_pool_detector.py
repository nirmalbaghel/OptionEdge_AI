from __future__ import annotations
from typing import Any, Dict, List

class LiquidityPoolDetector:
    def detect(self,timeframe:str,candles:List[Dict[str,Any]])->List[Dict[str,Any]]:
        if len(candles)<10: return []
        highs=[float(c['high']) for c in candles[-40:]]; lows=[float(c['low']) for c in candles[-40:]]
        pools=[]
        for vals,typ in ((highs,'BUY_SIDE_LIQUIDITY'),(lows,'SELL_SIDE_LIQUIDITY')):
            tol=(max(vals)-min(vals))*0.015 if vals else 0
            seen=[]
            for v in vals:
                if any(abs(v-s)<=tol for s in seen): continue
                touches=sum(1 for x in vals if abs(x-v)<=tol)
                if touches>=3:
                    seen.append(v); pools.append({'type':typ,'timeframe':timeframe,'level':v,'touches':touches,'confidence':min(80,50+touches*6),'reason':f'{touches} equal-high/low touches'})
        return sorted(pools,key=lambda x:x['confidence'], reverse=True)[:8]
