from __future__ import annotations
from dataclasses import dataclass, field
from typing import List, Dict, Any

@dataclass
class DailyTradePlan:
    primary_bias: str
    preferred_strategy_families: List[str]
    blocked_strategy_families: List[str]
    max_risk_multiplier: float
    watch_levels: List[float] = field(default_factory=list)
    checklist: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

class DailyTradePlanBuilder:
    def build(self, bias, market_profile=None, chain=None) -> DailyTradePlan:
        preferred=[]; blocked=[]; risk=1.0
        if bias.opening_bias in {'BULLISH','BEARISH'}:
            preferred += ['DIRECTIONAL_SPREADS','VOLATILITY_BUYING']
        else:
            preferred += ['VOLATILITY_SELLING','MICROSTRUCTURE']
        if not bias.allow_short_vol: blocked.append('VOLATILITY_SELLING')
        if not bias.allow_directional: blocked.append('DIRECTIONAL_SPREADS')
        if bias.confidence < 45 or bias.confidence > 75: risk=.55
        levels=[]
        if market_profile:
            levels += [market_profile.poc, market_profile.value_area_high, market_profile.value_area_low]
        if chain:
            levels += [x for x in [chain.ce_oi_wall, chain.pe_oi_wall, chain.max_pain] if x]
        checklist=['Confirm live data quality','Verify event risk','Check option spread/liquidity','Validate RR after charges','Respect kill switch/manual controls']
        return DailyTradePlan(bias.opening_bias, preferred, blocked, risk, [round(l,2) for l in levels if l], checklist, {'bias': bias.__dict__})
