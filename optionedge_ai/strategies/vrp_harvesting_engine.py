from __future__ import annotations
from optionedge_ai.contracts.enums import OptionType, TransactionType
from .base_strategy import ProfessionalStrategyEngine, StrategyRuleSpec


class VrpHarvestingEngine(ProfessionalStrategyEngine):
    spec = StrategyRuleSpec(
        name="vrp_harvesting", family="VOLATILITY_SELLING", structure_type="DEFINED_RISK_VRP_CONDOR",
        market_conditions=('SIDEWAYS', 'LOW_VOL'), avoid_conditions=('EVENT_RISK', 'HIGH_VOL'), volatility_conditions=('HIGH_IV', 'NORMAL_IV'), skew_conditions=('IV_RICH_VS_REALIZED',), expiry_suitability=('NON_EVENT', 'DECAY_WINDOW'),
        entry_triggers=('IV/RV spread positive', 'Range contained'), exit_triggers=('VRP collapses', 'Range break', 'Vol expansion'), risk_model='Variance risk premium harvesting', max_loss_model='Condor max loss', margin_model='Defined-risk spread margin', liquidity_rule='Four-leg depth required', repair_rule='Close tested side, stop if RV expands', when_not_to_trade=('No IV/RV edge', 'Realized vol expanding', 'Event risk'),
        min_quality=68.0, defined_risk=True, complexity='COMPLEX_MARGIN'
    )

    def build_legs(self, chain, qty):
        return [self.toolkit.leg(chain,self._otm_call(chain,1),OptionType.CE,TransactionType.SELL,qty), self.toolkit.leg(chain,self._otm_call(chain,2),OptionType.CE,TransactionType.BUY,qty), self.toolkit.leg(chain,self._otm_put(chain,1),OptionType.PE,TransactionType.SELL,qty), self.toolkit.leg(chain,self._otm_put(chain,2),OptionType.PE,TransactionType.BUY,qty)]
