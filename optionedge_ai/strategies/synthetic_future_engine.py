from __future__ import annotations
from optionedge_ai.contracts.enums import OptionType, TransactionType
from .base_strategy import ProfessionalStrategyEngine, StrategyRuleSpec


class SyntheticFutureEngine(ProfessionalStrategyEngine):
    spec = StrategyRuleSpec(
        name="synthetic_future_arbitrage", family="ARBITRAGE", structure_type="PUT_CALL_PARITY_SYNTHETIC",
        market_conditions=('SIDEWAYS', 'TREND_UP', 'TREND_DOWN'), avoid_conditions=('HIGH_VOL',), volatility_conditions=('BASIS_EDGE', 'NORMAL_IV'), skew_conditions=('PARITY_MISPRICING',), expiry_suitability=('BASIS_WINDOW', 'MARGIN_APPROVED'),
        entry_triggers=('Futures/options basis edge', 'Put-call parity dislocation'), exit_triggers=('Basis normalizes', 'Margin stress', 'Directional stop'), risk_model='Synthetic futures basis/arbitrage', max_loss_model='Directional futures-equivalent exposure', margin_model='Broker margin required', liquidity_rule='ATM call/put and futures basis must be available', repair_rule='Neutralize both option legs and hedge if basis fails', when_not_to_trade=('No basis edge', 'No margin approval', 'Volatility shock'),
        min_quality=72.0, defined_risk=False, complexity='COMPLEX_MARGIN'
    )

    def build_legs(self, chain, qty):
        atm,_=self._atm_step(chain)
        return [self.toolkit.leg(chain,atm,OptionType.CE,TransactionType.BUY,qty), self.toolkit.leg(chain,atm,OptionType.PE,TransactionType.SELL,qty)]
