from __future__ import annotations
from optionedge_ai.contracts.enums import OptionType, TransactionType
from .base_strategy import ProfessionalStrategyEngine, StrategyRuleSpec


class ShortStraddleEngine(ProfessionalStrategyEngine):
    spec = StrategyRuleSpec(
        name="delta_neutral_short_straddle", family="VOLATILITY_SELLING", structure_type="ATM_SHORT_STRADDLE_WITH_WINGS_REQUIRED",
        market_conditions=('SIDEWAYS', 'LOW_VOL'), avoid_conditions=('EVENT_RISK', 'BREAKOUT', 'HIGH_VOL'), volatility_conditions=('HIGH_IV', 'NORMAL_IV'), skew_conditions=('ATM_PREMIUM_RICH',), expiry_suitability=('MARGIN_APPROVED', 'NON_EVENT'),
        entry_triggers=('Range compression', 'High IV/RV edge'), exit_triggers=('Range break', 'Gamma spike', 'Loss cap breach'), risk_model='Undefined-risk profile unless hedged by risk layer', max_loss_model='Unlimited tail unless protective wings attached', margin_model='Broker margin required', liquidity_rule='ATM CE/PE depth mandatory', repair_rule='Hedge/close tested side first', when_not_to_trade=('No hedge approval', 'Event risk', 'Expected move large'),
        min_quality=75.0, defined_risk=False, complexity='COMPLEX_MARGIN'
    )

    def build_legs(self, chain, qty):
        atm,_=self._atm_step(chain)
        return [self.toolkit.leg(chain,atm,OptionType.CE,TransactionType.SELL,qty), self.toolkit.leg(chain,atm,OptionType.PE,TransactionType.SELL,qty)]
