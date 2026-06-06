from __future__ import annotations
from optionedge_ai.contracts.enums import OptionType, TransactionType
from .base_strategy import ProfessionalStrategyEngine, StrategyRuleSpec


class LongStraddleEngine(ProfessionalStrategyEngine):
    spec = StrategyRuleSpec(
        name="long_straddle", family="VOLATILITY_BUYING", structure_type="ATM_LONG_GAMMA",
        market_conditions=('EVENT_RISK', 'BREAKOUT', 'RANGE_EXPANSION'), avoid_conditions=('SIDEWAYS', 'LOW_VOL'), volatility_conditions=('LOW_IV', 'IV_EXPANSION'), skew_conditions=('ATM_VOL_FAIR',), expiry_suitability=('EVENT_WINDOW', 'BREAKOUT_WINDOW'),
        entry_triggers=('Large move expected', 'IV expansion likely'), exit_triggers=('Move fails', 'Theta decay', 'IV crush'), risk_model='Defined-risk long volatility', max_loss_model='Premium paid', margin_model='Premium outflow', liquidity_rule='ATM CE/PE must be liquid', repair_rule='Exit both legs or delta-manage; no naked leg', when_not_to_trade=('Premium overpriced', 'No expected move', 'Theta dominates'),
        min_quality=68.0, defined_risk=True, complexity='STANDARD'
    )

    def build_legs(self, chain, qty):
        atm,_=self._atm_step(chain)
        return [self.toolkit.leg(chain,atm,OptionType.CE,TransactionType.BUY,qty), self.toolkit.leg(chain,atm,OptionType.PE,TransactionType.BUY,qty)]
