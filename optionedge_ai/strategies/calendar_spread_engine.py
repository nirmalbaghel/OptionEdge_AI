from __future__ import annotations
from optionedge_ai.contracts.enums import OptionType, TransactionType
from .base_strategy import ProfessionalStrategyEngine, StrategyRuleSpec


class CalendarSpreadEngine(ProfessionalStrategyEngine):
    spec = StrategyRuleSpec(
        name="calendar_spread", family="SKEW_RATIO", structure_type="TWO_EXPIRY_CALENDAR_SPREAD",
        market_conditions=('SIDEWAYS', 'EVENT_RISK'), avoid_conditions=('EXPIRY_GAMMA', 'TREND_UP', 'TREND_DOWN'), volatility_conditions=('TERM_STRUCTURE_EDGE', 'NORMAL_IV'), skew_conditions=('NEAR_FAR_IV_EDGE',), expiry_suitability=('NEXT_EXPIRY_REQUIRED', 'NON_ZERO_DTE'),
        entry_triggers=('Near IV rich vs far IV', 'Spot expected near strike'), exit_triggers=('Far IV crush', 'Spot leaves strike zone', 'Time stop'), risk_model='Term-structure spread', max_loss_model='Net debit plus far-leg decay risk', margin_model='Premium outflow; calendar margin check', liquidity_rule='Both expiries must have tradable rows', repair_rule='Close near short first if broken', when_not_to_trade=('No far expiry', 'Strong directional trend', 'Near expiry gamma unsafe'),
        min_quality=62.0, defined_risk=True, complexity='STANDARD'
    )

    def build_legs(self, chain, qty):
        atm,_=self._atm_step(chain); far=self.toolkit.far_expiry(chain) or 'NEXT_EXPIRY_REQUIRED'
        return [self.toolkit.leg(chain,atm,OptionType.CE,TransactionType.SELL,qty), self.toolkit.leg(chain,atm,OptionType.CE,TransactionType.BUY,qty, expiry=far)]
