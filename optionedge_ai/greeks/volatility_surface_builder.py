from __future__ import annotations
from typing import Any, Dict, List
from optionedge_ai.contracts.enums import OptionType
from optionedge_ai.greeks.implied_volatility_solver import ImpliedVolatilitySolver
from optionedge_ai.greeks.market_calendar import MarketCalendar
from optionedge_ai.greeks.iv_quality_filter import IVQualityFilter

class VolatilitySurfaceBuilder:
    """Builds bid/ask-mid IV points for full option chain."""
    def __init__(self, rate: float=0.065, fallback_iv: float=0.18, calendar: MarketCalendar | None=None):
        self.rate=rate; self.fallback_iv=fallback_iv; self.solver=ImpliedVolatilitySolver(); self.calendar=calendar or MarketCalendar(); self.filter=IVQualityFilter()
    def build(self, instrument: str, spot: float, expiry_rows: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
        raw=[]; warnings=[]
        for expiry, rows in expiry_rows.items():
            t=self.calendar.year_fraction_to_expiry(expiry)
            for r in rows:
                strike=float(r.get('strike') or 0)
                if strike<=0: continue
                for side,opt in (('ce',OptionType.CE),('pe',OptionType.PE)):
                    bid=float(r.get(f'{side}_bid') or 0); ask=float(r.get(f'{side}_ask') or 0); ltp=float(r.get(f'{side}_ltp') or 0)
                    mid=(bid+ask)/2 if bid>0 and ask>0 and ask>=bid else ltp
                    if mid<=0: continue
                    try: iv=self.solver.solve(mid, spot, strike, t, self.rate, opt)
                    except Exception:
                        iv=self.fallback_iv; warnings.append(f'fallback_iv:{expiry}:{strike}:{side}')
                    raw.append({'instrument':instrument,'expiry':expiry,'strike':strike,'option_type':opt.value,'price_mid':round(mid,4),'bid':bid,'ask':ask,'iv':round(max(0.001,min(5.0,iv)),6),'t_years':t,'moneyness':round(strike/max(1,spot),6)})
        filt=self.filter.filter_points(raw)
        smooth=self.filter.smooth_by_strike(filt['valid'])
        by_expiry={}
        for p in smooth:
            by_expiry.setdefault(p['expiry'],[]).append(p)
        return {'instrument':instrument,'spot':spot,'points':smooth,'rejected_points':filt['rejected'],'quality_score':filt['quality_score'],'median_iv':filt['median_iv'],'warnings':warnings,'by_expiry':by_expiry}
