from __future__ import annotations
from optionedge_ai.contracts.enums import OptionType, TransactionType
from .base_strategy import ProfessionalStrategyEngine, StrategyRuleSpec


class BullCallSpreadEngine(ProfessionalStrategyEngine):
    spec = StrategyRuleSpec(
        name="bull_call_spread", family="DIRECTIONAL_SPREADS", structure_type="VERTICAL_DEBIT_SPREAD",
        market_conditions=('TREND_UP', 'BREAKOUT'), avoid_conditions=('TREND_DOWN', 'CHOPPY'), volatility_conditions=('LOW_IV', 'IV_EXPANSION', 'NORMAL_IV'), skew_conditions=('CALL_SKEW_NOT_EXPENSIVE',), expiry_suitability=('INTRADAY', 'NON_EVENT', 'CONTROLLED_EXPIRY'),
        entry_triggers=('Bullish MTF confirmation', 'Breakout/retest or strong continuation candle'), exit_triggers=('Spread stop loss', 'Target hit', 'Trend invalidation'), risk_model='Defined-risk bullish debit spread', max_loss_model='Net debit paid', margin_model='Premium outflow only', liquidity_rule='Both legs must pass bid/ask/depth gate', repair_rule='Close both legs; never leave short call open', when_not_to_trade=('No bullish chart confirmation', 'Premium decay high without expected move', 'Spread too wide'),
        min_quality=65.0, defined_risk=True, complexity='STANDARD'
    )

    def build_legs(self, chain, qty):
        atm, _ = self._atm_step(chain)
        return [self.toolkit.leg(chain, atm, OptionType.CE, TransactionType.BUY, qty), self.toolkit.leg(chain, self._otm_call(chain,1), OptionType.CE, TransactionType.SELL, qty)]
