from __future__ import annotations
from typing import Any, Dict, List

class VannaCharmSurface:
    """Aggregates vanna/charm decay by strike and expiry."""
    def build(self, greeks_surface: Dict[str, Any]) -> Dict[str, Any]:
        by_expiry={}; heat=[]
        for exp, pts in greeks_surface.get('by_expiry',{}).items():
            rows=[]
            for p in pts:
                oi=float(p.get('oi') or 0)
                row={'strike':p['strike'],'option_type':p['option_type'],'vanna_exposure':round(float(p.get('vanna') or 0)*oi,6),'charm_exposure':round(float(p.get('charm') or 0)*oi,6)}
                rows.append(row); heat.append({**row,'expiry':exp})
            by_expiry[exp]=rows
        heat.sort(key=lambda x:abs(x['vanna_exposure'])+abs(x['charm_exposure']), reverse=True)
        return {'by_expiry':by_expiry,'top_decay_zones':heat[:30]}
