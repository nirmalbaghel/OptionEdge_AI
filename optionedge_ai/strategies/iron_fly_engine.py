from __future__ import annotations
from optionedge_ai.contracts.enums import OptionType, TransactionType
from .base_strategy import ProfessionalStrategyEngine, StrategyRuleSpec


class IronFlyEngine(ProfessionalStrategyEngine):
    spec = StrategyRuleSpec(
        name="iron_fly", family="VOLATILITY_SELLING", structure_type="FOUR_LEG_DEFINED_RISK_IRON_FLY",
        market_conditions=('SIDEWAYS', 'EXPIRY_GAMMA'), avoid_conditions=('BREAKOUT', 'HIGH_VOL', 'EVENT_RISK'), volatility_conditions=('HIGH_IV', 'NORMAL_IV'), skew_conditions=('ATM_PINNING_ACCEPTABLE',), expiry_suitability=('EXPIRY_CONTROLLED', 'NON_EVENT'),
        entry_triggers=('Spot pinned near ATM', 'Range compression', 'High credit available'), exit_triggers=('ATM break', 'Credit target', 'Wing SL'), risk_model='ATM defined-risk short premium', max_loss_model='Wing width minus net credit', margin_model='Defined-risk margin', liquidity_rule='ATM short legs and wings must be liquid', repair_rule='Close/roll threatened side; do not leave ATM naked', when_not_to_trade=('Trend day', 'High event risk', 'Wide expected move'),
        min_quality=62.0, defined_risk=True, complexity='COMPLEX_MARGIN'
    )

    def build_legs(self, chain, qty):
        atm,_=self._atm_step(chain)
        return [self.toolkit.leg(chain,atm,OptionType.CE,TransactionType.SELL,qty), self.toolkit.leg(chain,self._otm_call(chain,1),OptionType.CE,TransactionType.BUY,qty), self.toolkit.leg(chain,atm,OptionType.PE,TransactionType.SELL,qty), self.toolkit.leg(chain,self._otm_put(chain,1),OptionType.PE,TransactionType.BUY,qty)]
