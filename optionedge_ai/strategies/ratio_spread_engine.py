from __future__ import annotations
from optionedge_ai.contracts.enums import OptionType, TransactionType
from .base_strategy import ProfessionalStrategyEngine, StrategyRuleSpec


class RatioSpreadEngine(ProfessionalStrategyEngine):
    spec = StrategyRuleSpec(
        name="ratio_spread", family="SKEW_RATIO", structure_type="ONE_BY_TWO_RATIO_SPREAD",
        market_conditions=('SIDEWAYS', 'LOW_VOL'), avoid_conditions=('EVENT_RISK', 'HIGH_VOL'), volatility_conditions=('SKEW_EDGE', 'NORMAL_IV'), skew_conditions=('SELL_WING_RICH',), expiry_suitability=('MARGIN_APPROVED', 'NON_EVENT'),
        entry_triggers=('Skew rich wing', 'Spot expected contained'), exit_triggers=('Wing breach', 'Gamma risk spike', 'Margin stress'), risk_model='Skew-aware 1x2 structure', max_loss_model='Tail loss model; not allowed unless margin/gov approves', margin_model='Broker margin required', liquidity_rule='Long leg and two short legs must have depth', repair_rule='Buy back extra short first on adverse move', when_not_to_trade=('No margin approval', 'Event risk', 'Expected move threatens short wing'),
        min_quality=70.0, defined_risk=False, complexity='COMPLEX_MARGIN'
    )

    def build_legs(self, chain, qty):
        atm,_=self._atm_step(chain); direction=self._direction(chain)
        if direction=='BEARISH': return [self.toolkit.leg(chain,atm,OptionType.PE,TransactionType.BUY,qty), self.toolkit.leg(chain,self._otm_put(chain,1),OptionType.PE,TransactionType.SELL,qty*2)]
        return [self.toolkit.leg(chain,atm,OptionType.CE,TransactionType.BUY,qty), self.toolkit.leg(chain,self._otm_call(chain,1),OptionType.CE,TransactionType.SELL,qty*2)]
