from __future__ import annotations
from typing import Any, Dict, List
from optionedge_ai.contracts.enums import OptionType
from optionedge_ai.greeks.black_scholes import BlackScholesEngine
from optionedge_ai.greeks.market_calendar import MarketCalendar

class GreeksSurfaceBuilder:
    """Calculates full-chain Greeks from smoothed IV surface."""
    def __init__(self, rate: float=0.065, calendar: MarketCalendar | None=None):
        self.rate=rate; self.bs=BlackScholesEngine(); self.calendar=calendar or MarketCalendar()
    def build(self, surface: Dict[str, Any], spot_ref: float, regime_multiplier: float=1.0) -> Dict[str, Any]:
        by_expiry={}; all_rows=[]
        for expiry, pts in surface.get('by_expiry',{}).items():
            rows=[]
            for p in pts:
                opt=OptionType(p['option_type'])
                iv=max(0.001,float(p.get('iv_smoothed',p['iv']))*regime_multiplier)
                g=self.bs.greeks(spot_ref,float(p['strike']),float(p['t_years']),self.rate,iv,opt)
                row={**p,'iv_used':round(iv,6),'delta':round(g.delta,6),'gamma':round(g.gamma,10),'theta':round(g.theta,6),'vega':round(g.vega,6),'rho':round(g.rho,6),'charm':round(g.charm,6),'vanna':round(g.vanna,6)}
                rows.append(row); all_rows.append(row)
            by_expiry[expiry]=rows
        return {'by_expiry':by_expiry,'all':all_rows}
