from __future__ import annotations
from optionedge_ai.contracts.enums import OptionType, TransactionType
from .base_strategy import ProfessionalStrategyEngine, StrategyRuleSpec


class GammaScalpingEngine(ProfessionalStrategyEngine):
    spec = StrategyRuleSpec(
        name="gamma_scalping", family="VOLATILITY_BUYING", structure_type="LONG_GAMMA_DYNAMIC_HEDGE",
        market_conditions=('EXPIRY_GAMMA', 'HIGH_VOL', 'RANGE_EXPANSION'), avoid_conditions=('LOW_VOL', 'CHOPPY'), volatility_conditions=('LOW_IV', 'IV_EXPANSION', 'HIGH_VOL'), skew_conditions=('ATM_GAMMA_FAIR',), expiry_suitability=('HEDGE_RUNTIME_REQUIRED', 'CONTROLLED_DTE'),
        entry_triggers=('High realized move', 'Hedge runtime available'), exit_triggers=('Gamma scalping edge fades', 'Theta exceeds realized move', 'Hedge failure'), risk_model='Long gamma with hedge discipline', max_loss_model='Premium paid plus hedge slippage', margin_model='Premium outflow plus hedge capital', liquidity_rule='ATM CE/PE depth mandatory', repair_rule='Exit gamma or disable if hedge sync fails', when_not_to_trade=('No hedge runtime', 'Realized move weak', 'Theta dominance'),
        min_quality=72.0, defined_risk=False, complexity='STANDARD'
    )

    def build_legs(self, chain, qty):
        atm,_=self._atm_step(chain)
        return [self.toolkit.leg(chain,atm,OptionType.CE,TransactionType.BUY,qty), self.toolkit.leg(chain,atm,OptionType.PE,TransactionType.BUY,qty)]
