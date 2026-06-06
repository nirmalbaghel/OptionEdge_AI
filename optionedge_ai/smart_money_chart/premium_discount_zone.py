from __future__ import annotations
from typing import Any, Dict, List

class PremiumDiscountZone:
    def analyze(self,timeframe:str,candles:List[Dict[str,Any]])->Dict[str,Any]:
        look=candles[-80:] if len(candles)>80 else candles
        if not look: return {'zone':'UNKNOWN','score':50,'midpoint':None}
        hi=max(float(c['high']) for c in look); lo=min(float(c['low']) for c in look); close=float(look[-1]['close']); mid=(hi+lo)/2
        zone='PREMIUM' if close>mid else 'DISCOUNT' if close<mid else 'EQUILIBRIUM'
        return {'zone':zone,'high':hi,'low':lo,'midpoint':mid,'distance_pct':((close-mid)/mid*100 if mid else 0),'score':60 if zone!='EQUILIBRIUM' else 50,'reason':f'Price in {zone} zone vs dealing range'}
