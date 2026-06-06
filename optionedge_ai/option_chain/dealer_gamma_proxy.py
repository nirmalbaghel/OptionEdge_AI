from __future__ import annotations
from typing import Any, Dict, List

class DealerGammaProxy:
    """Approximates chain gamma exposure using row gamma and OI.

    This is not a real dealer book; it is a proxy useful for gamma-risk scoring.
    Convention: call OI gamma positive, put OI gamma negative by default to surface
    pin/acceleration zones; metadata should clearly treat it as approximation.
    """
    def estimate(self, rows: List[Dict[str, Any]], spot: float) -> Dict[str, Any]:
        levels=[]; net=0.0
        for r in rows:
            k=float(r.get('strike') or 0)
            ce_g=float(r.get('ce_gamma') or 0); pe_g=float(r.get('pe_gamma') or 0)
            ce_oi=float(r.get('ce_oi') or 0); pe_oi=float(r.get('pe_oi') or 0)
            gex=(ce_g*ce_oi - pe_g*pe_oi)*spot*spot*0.01
            net+=gex
            levels.append({'strike':k,'gamma_exposure':round(gex,4),'distance_pct':round((k-spot)/spot*100,3) if spot else 0})
        levels.sort(key=lambda x:abs(x['gamma_exposure']), reverse=True)
        state='PINNING' if abs(net)<sum(abs(x['gamma_exposure']) for x in levels[:10])*0.2 else ('POSITIVE_GAMMA' if net>0 else 'NEGATIVE_GAMMA')
        return {'net_gamma_exposure':round(net,4),'state':state,'levels':levels[:25]}
