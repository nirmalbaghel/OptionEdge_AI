from __future__ import annotations
from optionedge_ai.contracts.enums import OptionType, TransactionType
from .base_strategy import ProfessionalStrategyEngine, StrategyRuleSpec


class ExpiryPinningEngine(ProfessionalStrategyEngine):
    spec = StrategyRuleSpec(
        name="expiry_pinning", family="MICROSTRUCTURE", structure_type="NARROW_IRON_FLY_PINNING",
        market_conditions=('EXPIRY_GAMMA', 'SIDEWAYS'), avoid_conditions=('BREAKOUT', 'EVENT_RISK'), volatility_conditions=('HIGH_IV', 'NORMAL_IV'), skew_conditions=('PIN_STRIKE_STABLE',), expiry_suitability=('EXPIRY_ONLY', 'TIME_DECAY_WINDOW'),
        entry_triggers=('Spot near max-pain/pin', 'Opening range contained', 'Gamma pinning evidence'), exit_triggers=('Pin fails', 'Range expands', 'Wings threatened'), risk_model='Defined-risk expiry pinning iron fly', max_loss_model='Wing width minus credit', margin_model='Defined-risk margin', liquidity_rule='Pin strike legs and wings must be liquid', repair_rule='Exit threatened side; keep wings intact', when_not_to_trade=('Breakout active', 'Event risk', 'Spot far from pin'),
        min_quality=68.0, defined_risk=True, complexity='COMPLEX_MARGIN'
    )

    def build_legs(self, chain, qty):
        pin=self.toolkit.nearest(float(chain.max_pain or self.toolkit.atm(chain)), self.toolkit.strikes(chain)); step=self.toolkit.step(chain)
        return [self.toolkit.leg(chain,pin,OptionType.CE,TransactionType.SELL,qty), self.toolkit.leg(chain,pin+step,OptionType.CE,TransactionType.BUY,qty), self.toolkit.leg(chain,pin,OptionType.PE,TransactionType.SELL,qty), self.toolkit.leg(chain,pin-step,OptionType.PE,TransactionType.BUY,qty)]
