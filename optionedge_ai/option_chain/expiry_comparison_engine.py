from __future__ import annotations
from typing import Any, Dict, List

class ExpiryComparisonEngine:
    """Compares expiry chains when multiple expiries are supplied.

    Input can be a dict {expiry: rows}. Single-expiry mode returns neutral score.
    """
    def compare(self, expiry_rows: Dict[str, List[Dict[str, Any]]] | None) -> Dict[str, Any]:
        if not expiry_rows or len(expiry_rows)<2:
            return {'score':50.0,'term_oi_slope':0.0,'term_volume_slope':0.0,'expiries':[]}
        items=[]
        for exp, rows in expiry_rows.items():
            oi=sum(float(r.get('ce_oi') or 0)+float(r.get('pe_oi') or 0) for r in rows)
            vol=sum(float(r.get('ce_volume') or 0)+float(r.get('pe_volume') or 0) for r in rows)
            items.append({'expiry':exp,'oi':oi,'volume':vol})
        items.sort(key=lambda x:x['expiry'])
        oi_slope=(items[-1]['oi']-items[0]['oi'])/max(1,items[0]['oi'])
        vol_slope=(items[-1]['volume']-items[0]['volume'])/max(1,items[0]['volume'])
        score=max(0,min(100,50+oi_slope*20+vol_slope*10))
        return {'score':round(score,2),'term_oi_slope':round(oi_slope,4),'term_volume_slope':round(vol_slope,4),'expiries':items}
