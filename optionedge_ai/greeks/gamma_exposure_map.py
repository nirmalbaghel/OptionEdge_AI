from __future__ import annotations
from typing import Any, Dict, List

class GammaExposureMap:
    """Builds strike-wise gamma exposure maps from full-chain Greeks."""
    def build(self, greeks_surface: Dict[str, Any], spot: float) -> List[Dict[str, Any]]:
        levels={}
        for p in greeks_surface.get('all',[]):
            k=float(p['strike']); gamma=float(p.get('gamma') or 0); oi=float(p.get('oi') or 0); typ=p.get('option_type')
            signed=gamma*oi*spot*spot*0.01*(1 if typ=='CE' else -1)
            levels[k]=levels.get(k,0.0)+signed
        out=[{'strike':k,'gamma_exposure':round(v,6),'distance_pct':round((k-spot)/spot*100,4) if spot else 0} for k,v in levels.items()]
        out.sort(key=lambda x:abs(x['gamma_exposure']), reverse=True)
        return out
