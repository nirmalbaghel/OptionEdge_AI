from __future__ import annotations
from optionedge_ai.contracts.enums import OptionType, TransactionType
from .base_strategy import ProfessionalStrategyEngine, StrategyRuleSpec


class ShortStrangleEngine(ProfessionalStrategyEngine):
    spec = StrategyRuleSpec(
        name="delta_neutral_short_strangle", family="VOLATILITY_SELLING", structure_type="OTM_SHORT_STRANGLE_WITH_WINGS_REQUIRED",
        market_conditions=('SIDEWAYS', 'LOW_VOL'), avoid_conditions=('EVENT_RISK', 'BREAKOUT'), volatility_conditions=('HIGH_IV', 'NORMAL_IV'), skew_conditions=('WING_PREMIUM_RICH',), expiry_suitability=('MARGIN_APPROVED', 'NON_EVENT'),
        entry_triggers=('Range compression', 'High IV/RV edge'), exit_triggers=('Short strike breach', 'Gamma spike'), risk_model='Undefined-risk profile unless hedged', max_loss_model='Unlimited tail unless protective wings attached', margin_model='Broker margin required', liquidity_rule='OTM CE/PE depth mandatory', repair_rule='Buy back breached side first', when_not_to_trade=('No hedge approval', 'Event risk', 'Expected move threatens shorts'),
        min_quality=75.0, defined_risk=False, complexity='COMPLEX_MARGIN'
    )

    def build_legs(self, chain, qty):
        return [self.toolkit.leg(chain,self._otm_call(chain,1),OptionType.CE,TransactionType.SELL,qty), self.toolkit.leg(chain,self._otm_put(chain,1),OptionType.PE,TransactionType.SELL,qty)]
