from __future__ import annotations
from datetime import datetime
from typing import Any, Dict, List
from optionedge_ai.contracts.models import GreeksSurfaceSnapshot
from optionedge_ai.greeks.market_calendar import MarketCalendar
from optionedge_ai.greeks.forward_price_model import ForwardPriceModel
from optionedge_ai.greeks.volatility_surface_builder import VolatilitySurfaceBuilder
from optionedge_ai.greeks.iv_smile_model import IVSmileModel
from optionedge_ai.greeks.skew_curve_analyzer import SkewCurveAnalyzer
from optionedge_ai.greeks.term_structure_model import TermStructureModel
from optionedge_ai.greeks.greeks_surface_builder import GreeksSurfaceBuilder
from optionedge_ai.greeks.portfolio_greeks_engine import PortfolioGreeksEngine
from optionedge_ai.greeks.gamma_exposure_map import GammaExposureMap
from optionedge_ai.greeks.vanna_charm_surface import VannaCharmSurface
from optionedge_ai.greeks.scenario_greeks_simulator import ScenarioGreeksSimulator

class InstitutionalGreeksEngine:
    """Single-option + full-chain + position + portfolio + scenario Greeks engine."""
    def __init__(self, rate: float=0.065, fallback_iv: float=0.18, holidays: List[str] | None=None):
        self.calendar=MarketCalendar(holidays); self.forward=ForwardPriceModel(); self.surface=VolatilitySurfaceBuilder(rate,fallback_iv,self.calendar); self.smile=IVSmileModel(); self.skew=SkewCurveAnalyzer(); self.term=TermStructureModel(); self.greeks=GreeksSurfaceBuilder(rate,self.calendar); self.portfolio=PortfolioGreeksEngine(); self.gex=GammaExposureMap(); self.vc=VannaCharmSurface(); self.scenario=ScenarioGreeksSimulator(rate); self.rate=rate
    def build_full_snapshot(self, instrument: str, spot: float, future: float | None, expiry_rows: Dict[str, List[Dict[str, Any]]], proposed_legs: List[Any] | None=None, regime: str | None=None) -> GreeksSurfaceSnapshot:
        first_expiry=next(iter(expiry_rows.keys()), 'NEAREST_WEEKLY')
        t=self.calendar.year_fraction_to_expiry(first_expiry)
        spot_ref=self.forward.reference_spot(spot, future); fwd=self.forward.forward(spot,t,self.rate,future=future)
        regime_multiplier=1.0
        if regime and 'HIGH_VOL' in regime: regime_multiplier=1.08
        elif regime and 'LOW_VOL' in regime: regime_multiplier=0.95
        surface=self.surface.build(instrument,spot_ref,expiry_rows)
        # carry OI into surface points from raw rows
        oi_index={}
        for exp, rows in expiry_rows.items():
            for r in rows:
                for side,typ in (('ce','CE'),('pe','PE')):
                    oi_index[(exp,float(r.get('strike') or 0),typ)]=float(r.get(f'{side}_oi') or 0)
        for p in surface['points']:
            p['oi']=oi_index.get((p['expiry'],float(p['strike']),p['option_type']),0.0)
        greek_surface=self.greeks.build(surface,spot_ref,regime_multiplier)
        smiles=self.smile.build(surface); skews=self.skew.analyze(surface); term=self.term.build(surface); gex=self.gex.build(greek_surface,spot_ref); vc=self.vc.build(greek_surface); scenarios=self.scenario.simulate_chain(surface,spot_ref)
        proposed=self.portfolio.aggregate_legs(proposed_legs or [])
        warnings=list(surface.get('warnings',[]))
        expiry_surfaces={exp:{'greeks':rows,'smile':smiles.get(exp,{}),'skew':skews.get(exp,{})} for exp, rows in greek_surface.get('by_expiry',{}).items()}
        expiry_surfaces['_term_structure']=term; expiry_surfaces['_vanna_charm']=vc
        quality = float(surface.get('quality_score', 0) or 0)
        # Historical replay/test fixtures can use already-expired dates. In that
        # case IV filtering may return 0 even though the raw chain has usable rows.
        # Keep the surface visible with a conservative data-completeness score.
        raw_rows = sum(len(v or []) for v in (expiry_rows or {}).values()) or 0
        if quality <= 0 and surface.get('points'):
            quality = round(min(100.0, len(surface.get('points', [])) / max(1, raw_rows * 2) * 100.0), 2) or 1.0
        elif quality <= 0 and raw_rows > 0:
            quality = 1.0
        return GreeksSurfaceSnapshot(datetime.now(),instrument,spot_ref,fwd,expiry_surfaces, proposed.get('net_delta',0), proposed.get('net_gamma',0), proposed.get('net_theta',0), proposed.get('net_vega',0), proposed.get('net_rho',0), proposed.get('net_charm',0), proposed.get('net_vanna',0), gex, scenarios, quality, warnings)
