from __future__ import annotations
from optionedge_ai.contracts.enums import OptionType, TransactionType
from .base_strategy import ProfessionalStrategyEngine, StrategyRuleSpec


class IvExpansionBreakoutEngine(ProfessionalStrategyEngine):
    spec = StrategyRuleSpec(
        name="iv_expansion_breakout", family="VOLATILITY_BUYING", structure_type="IV_EXPANSION_DIRECTIONAL_LONG_GAMMA",
        market_conditions=('BREAKOUT', 'RANGE_EXPANSION'), avoid_conditions=('SIDEWAYS',), volatility_conditions=('LOW_IV', 'IV_EXPANSION'), skew_conditions=('TAIL_PREMIUM_FAIR',), expiry_suitability=('BREAKOUT_WINDOW', 'NON_EVENT'),
        entry_triggers=('Compression breakout', 'IV expansion starting'), exit_triggers=('Breakout fails', 'IV crush', 'Theta decay'), risk_model='Long-vol breakout structure', max_loss_model='Premium paid', margin_model='Premium outflow', liquidity_rule='Long option legs must have tight spreads', repair_rule='Exit quickly on failed expansion', when_not_to_trade=('No breakout', 'IV already too expensive', 'Low liquidity'),
        min_quality=66.0, defined_risk=True, complexity='STANDARD'
    )

    def build_legs(self, chain, qty):
        atm,_=self._atm_step(chain); direction=self._direction(chain)
        if direction=='BEARISH': return [self.toolkit.leg(chain,atm,OptionType.PE,TransactionType.BUY,qty), self.toolkit.leg(chain,self._otm_put(chain,1),OptionType.PE,TransactionType.SELL,qty)]
        return [self.toolkit.leg(chain,atm,OptionType.CE,TransactionType.BUY,qty), self.toolkit.leg(chain,self._otm_call(chain,1),OptionType.CE,TransactionType.SELL,qty)]
