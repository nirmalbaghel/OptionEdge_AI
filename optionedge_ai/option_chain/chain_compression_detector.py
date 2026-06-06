from __future__ import annotations
from typing import Any, Dict, List

class ChainCompressionDetector:
    """Detects option-chain compression/expansion from spread, IV and straddle proxies."""
    def detect(self, rows: List[Dict[str, Any]], atm: float | None, spot: float) -> Dict[str, Any]:
        if not rows: return {'state':'UNKNOWN','score':0.0,'reasons':['no rows']}
        near=[r for r in rows if atm is None or abs(float(r.get('strike') or 0)-atm)<=max(250,spot*0.01)] or rows
        spreads=[float(r.get('avg_spread_pct') or 0) for r in near if r.get('avg_spread_pct') is not None]
        ivs=[]
        for r in near:
            for side in ('ce','pe'):
                if r.get(f'{side}_iv') is not None: ivs.append(float(r.get(f'{side}_iv')))
        avg_spread=sum(spreads)/len(spreads) if spreads else 9.99
        avg_iv=sum(ivs)/len(ivs) if ivs else 0
        if avg_iv>0.28 or avg_spread>2.0: state='EXPANSION'
        elif avg_iv<0.14 and avg_spread<0.8: state='COMPRESSION'
        else: state='NORMAL'
        score=max(0,min(100,(avg_iv*220)+(avg_spread*12)))
        return {'state':state,'score':round(score,2),'avg_near_iv':round(avg_iv,4),'avg_near_spread':round(avg_spread,4)}
