from __future__ import annotations
from typing import Any, Dict, List

class StrikeStrengthModel:
    """ATM/ITM/OTM zone strength + OI-derived support/resistance confidence."""
    def analyze(self, rows: List[Dict[str, Any]], spot: float, atm: float | None) -> Dict[str, Any]:
        zones={'ATM':0.0,'ITM_CE_OTM_PE':0.0,'OTM_CE_ITM_PE':0.0}; support=[]; resistance=[]
        if atm is None and rows:
            atm=min([float(r.get('strike') or 0) for r in rows], key=lambda k:abs(k-spot))
        max_oi=max([float(r.get('ce_oi') or 0)+float(r.get('pe_oi') or 0) for r in rows] or [1])
        for r in rows:
            k=float(r.get('strike') or 0); ce=float(r.get('ce_oi') or 0); pe=float(r.get('pe_oi') or 0)
            dist=abs(k-(atm or spot))
            if dist<=1e-9 or dist<=max(50,spot*0.0025): zones['ATM']+=ce+pe
            elif k>spot: zones['OTM_CE_ITM_PE']+=ce+pe
            else: zones['ITM_CE_OTM_PE']+=ce+pe
            support_conf=min(100,pe/max_oi*100); resist_conf=min(100,ce/max_oi*100)
            if pe>0: support.append({'strike':k,'confidence':round(support_conf,2),'pe_oi':pe})
            if ce>0: resistance.append({'strike':k,'confidence':round(resist_conf,2),'ce_oi':ce})
        total=sum(zones.values()) or 1.0
        zone_strength={k:round(v/total*100,2) for k,v in zones.items()}
        support.sort(key=lambda x:x['confidence'], reverse=True); resistance.sort(key=lambda x:x['confidence'], reverse=True)
        sr_conf=round(((support[0]['confidence'] if support else 0)+(resistance[0]['confidence'] if resistance else 0))/2,2)
        return {'zone_strength':zone_strength,'support_levels':support[:5],'resistance_levels':resistance[:5],'support_resistance_confidence':sr_conf}
