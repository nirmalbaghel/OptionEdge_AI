from __future__ import annotations
from typing import Any, Dict, List

class OIVelocityAnalyzer:
    """Measures OI change speed and direction per strike.

    Expected row fields are ce_oi, pe_oi, ce_prev_oi/pe_prev_oi or ce_oi_change/
    pe_oi_change. If previous OI is unavailable it degrades gracefully to zero
    velocity and marks the metadata so the strategy engine can reduce confidence.
    """
    def analyze(self, rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        ranked=[]; total_abs=0.0; directional=0.0; missing=0
        for r in rows:
            strike=float(r.get('strike') or 0)
            ce_now=float(r.get('ce_oi') or 0); pe_now=float(r.get('pe_oi') or 0)
            ce_change=self._change(r,'ce',ce_now); pe_change=self._change(r,'pe',pe_now)
            if ce_change is None or pe_change is None:
                missing+=1; ce_change=ce_change or 0.0; pe_change=pe_change or 0.0
            total_abs += abs(ce_change)+abs(pe_change)
            directional += pe_change - ce_change
            ranked.append({'strike':strike,'ce_oi_velocity':ce_change,'pe_oi_velocity':pe_change,'net_support_velocity':pe_change-ce_change,'abs_velocity':abs(ce_change)+abs(pe_change)})
        ranked.sort(key=lambda x:x['abs_velocity'], reverse=True)
        score=min(100.0, total_abs/50000.0) if rows else 0.0
        direction='SUPPORT_BUILDING' if directional>0 else 'RESISTANCE_BUILDING' if directional<0 else 'NEUTRAL'
        return {'score':round(score,2),'direction':direction,'ranked':ranked[:20],'missing_previous_oi_rows':missing}
    def _change(self,r,side,now):
        if r.get(f'{side}_oi_change') is not None:
            return float(r.get(f'{side}_oi_change') or 0)
        prev=r.get(f'{side}_prev_oi')
        if prev is None:
            return None
        return now-float(prev or 0)
