from __future__ import annotations
from optionedge_ai.contracts.enums import OptionType, TransactionType
from .base_strategy import ProfessionalStrategyEngine, StrategyRuleSpec


class BearPutSpreadEngine(ProfessionalStrategyEngine):
    spec = StrategyRuleSpec(
        name="bear_put_spread", family="DIRECTIONAL_SPREADS", structure_type="VERTICAL_DEBIT_SPREAD",
        market_conditions=('TREND_DOWN', 'BREAKOUT'), avoid_conditions=('TREND_UP', 'CHOPPY'), volatility_conditions=('LOW_IV', 'IV_EXPANSION', 'NORMAL_IV'), skew_conditions=('PUT_SKEW_NOT_EXPENSIVE',), expiry_suitability=('INTRADAY', 'NON_EVENT', 'CONTROLLED_EXPIRY'),
        entry_triggers=('Bearish MTF confirmation', 'Breakdown/retest or strong continuation candle'), exit_triggers=('Spread stop loss', 'Target hit', 'Trend invalidation'), risk_model='Defined-risk bearish debit spread', max_loss_model='Net debit paid', margin_model='Premium outflow only', liquidity_rule='Both PE legs must pass bid/ask/depth gate', repair_rule='Close both legs; never leave short put open', when_not_to_trade=('No bearish chart confirmation', 'Put premium overpriced', 'Spread too wide'),
        min_quality=65.0, defined_risk=True, complexity='STANDARD'
    )

    def build_legs(self, chain, qty):
        atm, _ = self._atm_step(chain)
        return [self.toolkit.leg(chain, atm, OptionType.PE, TransactionType.BUY, qty), self.toolkit.leg(chain, self._otm_put(chain,1), OptionType.PE, TransactionType.SELL, qty)]
