from __future__ import annotations
from optionedge_ai.contracts.enums import OptionType, TransactionType
from .base_strategy import ProfessionalStrategyEngine, StrategyRuleSpec


class OiShiftBreakoutEngine(ProfessionalStrategyEngine):
    spec = StrategyRuleSpec(
        name="oi_shift_breakout", family="MICROSTRUCTURE", structure_type="OI_CONFIRMED_DIRECTIONAL_SPREAD",
        market_conditions=('BREAKOUT', 'TREND_UP', 'TREND_DOWN'), avoid_conditions=('CHOPPY',), volatility_conditions=('IV_EXPANSION', 'NORMAL_IV'), skew_conditions=('OI_UNWINDING_ALIGNED',), expiry_suitability=('INTRADAY', 'BREAKOUT_WINDOW'),
        entry_triggers=('OI shift aligns with breakout', 'Volume confirms level break'), exit_triggers=('OI reversal', 'False breakout', 'Spread SL'), risk_model='OI/orderflow confirmed directional spread', max_loss_model='Debit spread max debit', margin_model='Premium outflow', liquidity_rule='Selected directional legs must be liquid', repair_rule='Close both legs if OI shift reverses', when_not_to_trade=('No OI confirmation', 'Fakeout risk high', 'Premium decay high'),
        min_quality=66.0, defined_risk=True, complexity='STANDARD'
    )

    def build_legs(self, chain, qty):
        atm,_=self._atm_step(chain); direction=self._direction(chain)
        if direction=='BEARISH': return [self.toolkit.leg(chain,atm,OptionType.PE,TransactionType.BUY,qty), self.toolkit.leg(chain,self._otm_put(chain,1),OptionType.PE,TransactionType.SELL,qty)]
        return [self.toolkit.leg(chain,atm,OptionType.CE,TransactionType.BUY,qty), self.toolkit.leg(chain,self._otm_call(chain,1),OptionType.CE,TransactionType.SELL,qty)]
