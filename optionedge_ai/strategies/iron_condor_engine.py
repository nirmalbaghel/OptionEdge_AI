from __future__ import annotations
from optionedge_ai.contracts.enums import OptionType, TransactionType
from .base_strategy import ProfessionalStrategyEngine, StrategyRuleSpec


class IronCondorEngine(ProfessionalStrategyEngine):
    spec = StrategyRuleSpec(
        name="iron_condor", family="VOLATILITY_SELLING", structure_type="FOUR_LEG_DEFINED_RISK_CONDOR",
        market_conditions=('SIDEWAYS', 'LOW_VOL'), avoid_conditions=('BREAKOUT', 'EVENT_RISK', 'HIGH_VOL'), volatility_conditions=('HIGH_IV', 'NORMAL_IV'), skew_conditions=('SKEW_NOT_EXTREME',), expiry_suitability=('NON_EVENT', 'TIME_DECAY_WINDOW'),
        entry_triggers=('Range confirmed', 'Expected move contained', 'Short strikes outside value area'), exit_triggers=('Profit target', 'Range break', 'Wing breach', 'Vol expansion'), risk_model='Defined-risk short-volatility range strategy', max_loss_model='Max wing width minus net credit', margin_model='Defined-risk margin by widest wing', liquidity_rule='All four legs require depth and reasonable spreads', repair_rule='Close threatened side first, keep hedge active', when_not_to_trade=('Breakout regime', 'Event risk', 'Expected move outside shorts'),
        min_quality=62.0, defined_risk=True, complexity='COMPLEX_MARGIN'
    )

    def build_legs(self, chain, qty):
        return [self.toolkit.leg(chain,self._otm_call(chain,1),OptionType.CE,TransactionType.SELL,qty), self.toolkit.leg(chain,self._otm_call(chain,2),OptionType.CE,TransactionType.BUY,qty), self.toolkit.leg(chain,self._otm_put(chain,1),OptionType.PE,TransactionType.SELL,qty), self.toolkit.leg(chain,self._otm_put(chain,2),OptionType.PE,TransactionType.BUY,qty)]
