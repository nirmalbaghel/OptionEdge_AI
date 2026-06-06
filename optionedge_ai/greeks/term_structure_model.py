from __future__ import annotations
from typing import Any, Dict

class TermStructureModel:
    """Compares expiry-level IV term structure."""
    def build(self, surface: Dict[str, Any]) -> Dict[str, Any]:
        items=[]
        for exp, pts in surface.get('by_expiry',{}).items():
            ivs=[float(p.get('iv_smoothed',p['iv'])) for p in pts]
            t=max([float(p.get('t_years') or 0) for p in pts] or [0])
            if ivs: items.append({'expiry':exp,'t_years':t,'avg_iv':round(sum(ivs)/len(ivs),6)})
        items.sort(key=lambda x:x['t_years'])
        slope=0.0
        if len(items)>=2: slope=(items[-1]['avg_iv']-items[0]['avg_iv'])/max(0.001,items[-1]['t_years']-items[0]['t_years'])
        state='CONTANGO' if slope>0.01 else 'BACKWARDATION' if slope<-0.01 else 'FLAT'
        return {'state':state,'slope':round(slope,6),'items':items}
