from __future__ import annotations
from typing import Any, Dict, List
class VolumeConfirmationEngine:
    def score(self, candles: List[Dict[str, Any]]) -> Dict[str, Any]:
        if len(candles)<10: return {'score':50.0,'confirmed':False,'ratio':1.0,'reason':'Insufficient volume history'}
        v=float(candles[-1].get('volume') or 0); avg=sum(float(c.get('volume') or 0) for c in candles[-10:-1])/9
        ratio=v/avg if avg>0 else 1.0
        score=max(0,min(100,50+(ratio-1)*35))
        return {'score':round(score,2),'confirmed':ratio>=1.15,'ratio':round(ratio,3),'reason':f'Volume ratio {ratio:.2f}'}
