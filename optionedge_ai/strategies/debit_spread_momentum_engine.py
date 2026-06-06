from __future__ import annotations
from optionedge_ai.contracts.enums import OptionType, TransactionType
from .base_strategy import ProfessionalStrategyEngine, StrategyRuleSpec


class DebitSpreadMomentumEngine(ProfessionalStrategyEngine):
    spec = StrategyRuleSpec(
        name="debit_spread_momentum", family="DIRECTIONAL_SPREADS", structure_type="MOMENTUM_ALIGNED_DEBIT_SPREAD",
        market_conditions=('TREND_UP', 'TREND_DOWN', 'BREAKOUT'), avoid_conditions=('CHOPPY',), volatility_conditions=('LOW_IV', 'NORMAL_IV', 'IV_EXPANSION'), skew_conditions=('DIRECTIONAL_PREMIUM_FAIR',), expiry_suitability=('INTRADAY', 'MOMENTUM_WINDOW'),
        entry_triggers=('Trend continuation', 'Entry timing validated'), exit_triggers=('Momentum fades', 'VWAP/structure break', 'Spread SL'), risk_model='Directional momentum debit spread', max_loss_model='Net debit paid', margin_model='Premium outflow', liquidity_rule='Directional legs must be liquid', repair_rule='Exit both legs on momentum invalidation', when_not_to_trade=('Choppy market', 'Premium decay high', 'Entry late'),
        min_quality=66.0, defined_risk=True, complexity='STANDARD'
    )

    def build_legs(self, chain, qty):
        atm,_=self._atm_step(chain); direction=self._direction(chain)
        if direction=='BEARISH': return [self.toolkit.leg(chain,atm,OptionType.PE,TransactionType.BUY,qty), self.toolkit.leg(chain,self._otm_put(chain,1),OptionType.PE,TransactionType.SELL,qty)]
        return [self.toolkit.leg(chain,atm,OptionType.CE,TransactionType.BUY,qty), self.toolkit.leg(chain,self._otm_call(chain,1),OptionType.CE,TransactionType.SELL,qty)]
