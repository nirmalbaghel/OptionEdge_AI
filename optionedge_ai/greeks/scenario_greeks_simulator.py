from __future__ import annotations
from typing import Any, Dict, List
from optionedge_ai.contracts.enums import OptionType
from optionedge_ai.greeks.black_scholes import BlackScholesEngine

class ScenarioGreeksSimulator:
    """Spot/vol shock simulation for chain/portfolio risk."""
    def __init__(self, rate: float=0.065): self.rate=rate; self.bs=BlackScholesEngine()
    def simulate_chain(self, surface: Dict[str, Any], spot: float, spot_shocks=(-0.02,0.0,0.02), vol_shocks=(-0.05,0.0,0.05)) -> List[Dict[str, Any]]:
        results=[]
        pts=surface.get('points') or surface.get('all') or []
        for ds in spot_shocks:
            for dv in vol_shocks:
                shocked_spot=spot*(1+ds); net_delta=net_gamma=net_theta=net_vega=0.0
                for p in pts:
                    iv=max(0.01,float(p.get('iv_smoothed',p.get('iv_used',p.get('iv',0.18))))+dv)
                    g=self.bs.greeks(shocked_spot,float(p['strike']),float(p.get('t_years') or 1/365),self.rate,iv,OptionType(p['option_type']))
                    oi=float(p.get('oi') or 0)
                    net_delta+=g.delta*oi; net_gamma+=g.gamma*oi; net_theta+=g.theta*oi; net_vega+=g.vega*oi
                results.append({'spot_shock_pct':round(ds*100,2),'vol_shock_abs':round(dv,4),'spot':round(shocked_spot,2),'chain_delta':round(net_delta,4),'chain_gamma':round(net_gamma,8),'chain_theta':round(net_theta,4),'chain_vega':round(net_vega,4)})
        return results
