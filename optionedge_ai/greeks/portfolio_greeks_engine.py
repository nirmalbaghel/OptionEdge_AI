from __future__ import annotations
from typing import Any, Dict, List

class PortfolioGreeksEngine:
    """Aggregates position and proposed-trade Greeks."""
    def aggregate_legs(self, legs: List[Any]) -> Dict[str, float]:
        totals={'net_delta':0.0,'net_gamma':0.0,'net_theta':0.0,'net_vega':0.0,'net_rho':0.0,'net_charm':0.0,'net_vanna':0.0}
        for leg in legs or []:
            sign=1.0 if getattr(leg,'transaction',None) and getattr(leg.transaction,'value',leg.transaction)=='BUY' else -1.0
            q=float(getattr(leg,'quantity',0) or 0)
            totals['net_delta']+=sign*q*float(getattr(leg,'delta',0) or 0)
            totals['net_gamma']+=sign*q*float(getattr(leg,'gamma',0) or 0)
            totals['net_theta']+=sign*q*float(getattr(leg,'theta',0) or 0)
            totals['net_vega']+=sign*q*float(getattr(leg,'vega',0) or 0)
        return {k:round(v,6) for k,v in totals.items()}
    def aggregate_chain(self, greeks_surface: Dict[str, Any]) -> Dict[str, float]:
        totals={'chain_abs_delta':0.0,'chain_abs_gamma':0.0,'chain_abs_vega':0.0,'chain_theta':0.0}
        for p in greeks_surface.get('all',[]):
            oi=float(p.get('oi') or p.get('open_interest') or 0)
            totals['chain_abs_delta']+=abs(float(p.get('delta') or 0))*oi
            totals['chain_abs_gamma']+=abs(float(p.get('gamma') or 0))*oi
            totals['chain_abs_vega']+=abs(float(p.get('vega') or 0))*oi
            totals['chain_theta']+=float(p.get('theta') or 0)*oi
        return {k:round(v,6) for k,v in totals.items()}
