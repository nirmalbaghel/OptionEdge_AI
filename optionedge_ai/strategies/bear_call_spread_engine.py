from __future__ import annotations
from optionedge_ai.contracts.enums import OptionType, TransactionType
from .base_strategy import ProfessionalStrategyEngine, StrategyRuleSpec


class BearCallSpreadEngine(ProfessionalStrategyEngine):
    spec = StrategyRuleSpec(
        name="bear_call_spread", family="DIRECTIONAL_SPREADS", structure_type="VERTICAL_CREDIT_SPREAD",
        market_conditions=('TREND_DOWN', 'SIDEWAYS'), avoid_conditions=('TREND_UP', 'EVENT_RISK'), volatility_conditions=('HIGH_IV', 'NORMAL_IV'), skew_conditions=('CALL_SKEW_ACCEPTABLE',), expiry_suitability=('INTRADAY', 'NON_EVENT'),
        entry_triggers=('Bearish/range resistance holds', 'Short call above resistance'), exit_triggers=('Credit decay target', 'Resistance break', 'Spread SL'), risk_model='Defined-risk bearish credit spread', max_loss_model='Width minus credit', margin_model='Margin blocked for spread risk', liquidity_rule='Short and hedge legs must be liquid', repair_rule='Buy back spread or repair with hedge first', when_not_to_trade=('Resistance weak', 'Event risk nearby', 'Spread credit too small'),
        min_quality=65.0, defined_risk=True, complexity='COMPLEX_MARGIN'
    )

    def build_legs(self, chain, qty):
        return [self.toolkit.leg(chain, self._otm_call(chain,1), OptionType.CE, TransactionType.SELL, qty), self.toolkit.leg(chain, self._otm_call(chain,2), OptionType.CE, TransactionType.BUY, qty)]
