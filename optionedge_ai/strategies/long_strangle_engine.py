from __future__ import annotations
from optionedge_ai.contracts.enums import OptionType, TransactionType
from .base_strategy import ProfessionalStrategyEngine, StrategyRuleSpec


class LongStrangleEngine(ProfessionalStrategyEngine):
    spec = StrategyRuleSpec(
        name="long_strangle", family="VOLATILITY_BUYING", structure_type="OTM_LONG_GAMMA",
        market_conditions=('EVENT_RISK', 'RANGE_EXPANSION', 'BREAKOUT'), avoid_conditions=('CHOPPY', 'SIDEWAYS'), volatility_conditions=('LOW_IV', 'IV_EXPANSION'), skew_conditions=('TAIL_OPTIONS_FAIR',), expiry_suitability=('EVENT_WINDOW', 'BREAKOUT_WINDOW'),
        entry_triggers=('Large tail move expected', 'OTM options affordable'), exit_triggers=('Move fails', 'Theta decay', 'IV crush'), risk_model='Defined-risk tail volatility', max_loss_model='Premium paid', margin_model='Premium outflow', liquidity_rule='OTM CE/PE must be liquid', repair_rule='Exit both legs; do not hold dead premium', when_not_to_trade=('No tail move setup', 'OTM premium overpriced', 'Low liquidity'),
        min_quality=68.0, defined_risk=True, complexity='STANDARD'
    )

    def build_legs(self, chain, qty):
        return [self.toolkit.leg(chain,self._otm_call(chain,1),OptionType.CE,TransactionType.BUY,qty), self.toolkit.leg(chain,self._otm_put(chain,1),OptionType.PE,TransactionType.BUY,qty)]
