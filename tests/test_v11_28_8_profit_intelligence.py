from types import SimpleNamespace
from optionedge_ai.contracts.enums import StrategyFamily, MarketRegime
from optionedge_ai.contracts.models import StrategyProfile
from optionedge_ai.intelligence import CapitalAwareStrategySelector, PremiumQualityEngine, TradeFollowupEngine
from optionedge_ai.intelligence.models import IntelligenceCheck

class Settings:
    def __init__(self, d): self.d=d
    def get(self,k,default=None): return self.d.get(k, default)

def chain(liq=70, spread=70, oi=65):
    return SimpleNamespace(liquidity_score=liq, spread_score=spread, oi_score=oi, spot_price=55000)

def vol(iv=50, pct=50):
    return SimpleNamespace(iv_rank=iv, iv_percentile=pct)

def profile(name, family=StrategyFamily.DIRECTIONAL_SPREADS, risk='DEFINED_RISK'):
    return StrategyProfile(name, family, [MarketRegime.TREND_UP], [], risk, 'x')

def test_small_capital_blocks_undefined_margin_heavy():
    gate=CapitalAwareStrategySelector(Settings({'capital.starting_capital':50000,'capital.small_capital_mode':True}))
    p=profile('delta_neutral_short_straddle', StrategyFamily.VOLATILITY_SELLING, 'UNDEFINED_RISK')
    r=gate.evaluate(strategy_profile=p, chain=chain())
    assert not r.approved
    assert r.action == 'REJECT'
    assert r.metrics['small_capital_mode'] is True

def test_small_capital_allows_defined_risk_spread():
    gate=CapitalAwareStrategySelector(Settings({'capital.starting_capital':50000,'capital.small_capital_mode':True}))
    p=profile('bull_call_spread')
    r=gate.evaluate(strategy_profile=p, chain=chain())
    assert r.approved
    assert r.metrics['position_rule'] == 'DEFINED_RISK_LOW_QUANTITY_ONLY'

def test_premium_quality_blocks_expensive_option_buying_without_momentum():
    p=profile('bull_call_spread')
    r=PremiumQualityEngine().evaluate(strategy_profile=p, chain=chain(70,70,70), volatility=vol(80,80), prediction={'premium_decay_risk':'HIGH','entry_quality_grade':'C'})
    assert not r.approved
    assert 'Expensive option buying blocked' in r.reasons[0]

def test_followup_engine_keeps_near_miss_on_watch():
    t=IntelligenceCheck('adaptive_threshold_engine', False, 'WAIT', 90, 'WARN', [], [], {'required_score':75})
    e=IntelligenceCheck('entry_timing_validator', True, 'WAIT', 70, 'WARN', ['Need candle confirmation'], [])
    m=IntelligenceCheck('mtf_confirmation_engine', True, 'ALLOW', 65, 'INFO', [], [])
    c=IntelligenceCheck('trend_continuation_permission_engine', True, 'WAIT_FOR_CONFIRMATION', 70, 'WARN', [], [])
    r=TradeFollowupEngine().evaluate(strategy_name='bull_call_spread', quality_score=71, threshold_check=t, entry_check=e, mtf_check=m, continuation_check=c)
    assert r.action == 'WATCH_NEXT_1_3_CANDLES'
