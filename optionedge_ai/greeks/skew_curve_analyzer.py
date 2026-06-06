from __future__ import annotations
from typing import Any, Dict

class SkewCurveAnalyzer:
    """Computes call/put and wing skew curves."""
    def analyze(self, surface: Dict[str, Any]) -> Dict[str, Any]:
        out={}
        for expiry, pts in surface.get('by_expiry',{}).items():
            strikes=sorted(set(float(p['strike']) for p in pts)); curve=[]
            for k in strikes:
                ce=[p for p in pts if p['strike']==k and p['option_type']=='CE']; pe=[p for p in pts if p['strike']==k and p['option_type']=='PE']
                if ce and pe:
                    skew=float(pe[0].get('iv_smoothed',pe[0]['iv']))-float(ce[0].get('iv_smoothed',ce[0]['iv']))
                    curve.append({'strike':k,'put_call_skew':round(skew,6)})
            avg=sum(abs(x['put_call_skew']) for x in curve)/max(1,len(curve))
            out[expiry]={'avg_abs_skew':round(avg,6),'curve':curve,'state':'PUT_SKEW' if curve and sum(x['put_call_skew'] for x in curve)>0 else 'CALL_SKEW' if curve else 'UNKNOWN'}
        return out
