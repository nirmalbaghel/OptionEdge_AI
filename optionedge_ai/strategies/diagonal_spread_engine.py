from __future__ import annotations
from optionedge_ai.contracts.enums import OptionType, TransactionType
from .base_strategy import ProfessionalStrategyEngine, StrategyRuleSpec


class DiagonalSpreadEngine(ProfessionalStrategyEngine):
    spec = StrategyRuleSpec(
        name="diagonal_spread", family="SKEW_RATIO", structure_type="DIAGONAL_TERM_DIRECTIONAL_SPREAD",
        market_conditions=('TREND_UP', 'TREND_DOWN', 'SIDEWAYS'), avoid_conditions=('EVENT_RISK',), volatility_conditions=('TERM_STRUCTURE_EDGE', 'NORMAL_IV'), skew_conditions=('SKEW_ALIGNED',), expiry_suitability=('NEXT_EXPIRY_REQUIRED', 'NON_EVENT'),
        entry_triggers=('Directional bias plus term edge', 'Far option supports trend'), exit_triggers=('Direction invalidates', 'Term edge collapses', 'Time stop'), risk_model='Term-directional defined-risk diagonal', max_loss_model='Net debit plus assignment/near-leg risk', margin_model='Margin/premium combined', liquidity_rule='Near and far strikes must pass liquidity', repair_rule='Close short near leg first', when_not_to_trade=('No far expiry', 'Skew against direction', 'Illiquid far leg'),
        min_quality=62.0, defined_risk=True, complexity='STANDARD'
    )

    def build_legs(self, chain, qty):
        far=self.toolkit.far_expiry(chain) or 'NEXT_EXPIRY_REQUIRED'; direction=self._direction(chain); atm,_=self._atm_step(chain)
        if direction=='BEARISH': return [self.toolkit.leg(chain,self._otm_put(chain,1),OptionType.PE,TransactionType.SELL,qty), self.toolkit.leg(chain,atm,OptionType.PE,TransactionType.BUY,qty, expiry=far)]
        return [self.toolkit.leg(chain,self._otm_call(chain,1),OptionType.CE,TransactionType.SELL,qty), self.toolkit.leg(chain,atm,OptionType.CE,TransactionType.BUY,qty, expiry=far)]
