from __future__ import annotations
from optionedge_ai.contracts.enums import OptionType, TransactionType
from .base_strategy import ProfessionalStrategyEngine, StrategyRuleSpec


class BackspreadEngine(ProfessionalStrategyEngine):
    spec = StrategyRuleSpec(
        name="backspread", family="SKEW_RATIO", structure_type="ONE_BY_TWO_CONVEX_BACKSPREAD",
        market_conditions=('EVENT_RISK', 'BREAKOUT', 'RANGE_EXPANSION'), avoid_conditions=('SIDEWAYS', 'LOW_VOL'), volatility_conditions=('LOW_IV', 'IV_EXPANSION', 'NORMAL_IV'), skew_conditions=('TAIL_OPTION_NOT_OVERPRICED',), expiry_suitability=('BREAKOUT_WINDOW', 'CONTROLLED_RISK'),
        entry_triggers=('Large move expected', 'Convex payoff positive', 'Loss valley acceptable'), exit_triggers=('Failed breakout', 'Loss valley hit', 'IV crush'), risk_model='Convex tail-move structure', max_loss_model='Loss valley between short and long strikes', margin_model='Broker margin for short leg', liquidity_rule='All legs must be liquid; long wing depth important', repair_rule='Close short leg first if breakout fails', when_not_to_trade=('No expected move', 'IV too expensive', 'Loss valley too wide'),
        min_quality=70.0, defined_risk=True, complexity='STANDARD'
    )

    def build_legs(self, chain, qty):
        atm,_=self._atm_step(chain); direction=self._direction(chain)
        if direction=='BEARISH': return [self.toolkit.leg(chain,atm,OptionType.PE,TransactionType.SELL,qty), self.toolkit.leg(chain,self._otm_put(chain,1),OptionType.PE,TransactionType.BUY,qty*2)]
        return [self.toolkit.leg(chain,atm,OptionType.CE,TransactionType.SELL,qty), self.toolkit.leg(chain,self._otm_call(chain,1),OptionType.CE,TransactionType.BUY,qty*2)]
