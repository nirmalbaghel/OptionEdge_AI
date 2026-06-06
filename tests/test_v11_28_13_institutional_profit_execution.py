from __future__ import annotations

from pathlib import Path

from optionedge_ai.intelligence.small_capital_risk_allocator_v2 import SmallCapitalRiskAllocatorV2
from optionedge_ai.intelligence.strategy_playbook_engine import StrategyPlaybookEngine
from optionedge_ai.intelligence.live_execution_safety_v2 import LiveExecutionSafetyV2
from optionedge_ai.intelligence.advanced_exit_intelligence_engine import AdvancedExitIntelligenceEngine
from optionedge_ai.intelligence.adaptive_learning_calibrator_v2 import AdaptiveLearningCalibratorV2
from optionedge_ai.backtesting.real_option_premium_replay_engine import RealOptionPremiumReplayEngine
from optionedge_ai.backtesting.historical_market_data_collector import HistoricalMarketDataCollector
from optionedge_ai.analytics import TradePerformanceAnalytics

class Settings:
    def __init__(self, d): self.d=d
    def get(self, k, default=None): return self.d.get(k, default)
class Profile:
    name='delta_neutral_short_straddle'; risk_type='UNDEFINED_RISK'; family='VOLATILITY_SELLING'
class Chain:
    liquidity_score=70; spread_score=70; oi_score=70; spot_price=24000
class RR:
    max_loss=500

def test_small_capital_blocks_undefined_risk():
    check=SmallCapitalRiskAllocatorV2(Settings({'capital.starting_capital':50000,'capital.small_capital_mode':True})).evaluate(strategy_profile=Profile(), chain=Chain(), rr=RR())
    assert not check.approved
    assert check.action == 'REJECT'
    assert 'undefined-risk' in check.reasons[0]

def test_playbook_blocks_wrong_direction():
    p=type('P',(),{'name':'bear_put_spread'})()
    trend=type('T',(),{'metrics':{'trend_day_type':'STRONG_BULLISH_TREND_DAY'}})()
    lunch=type('L',(),{'metrics':{'lunch_context':'HEALTHY_TREND_PULLBACK'}})()
    cap=type('C',(),{'metrics':{'small_capital_mode':True}})()
    check=StrategyPlaybookEngine().evaluate(strategy_profile=p, trend_day=trend, lunch_context=lunch, capital_check=cap, chain=Chain())
    assert not check.approved
    assert check.metrics['active_playbook'] == 'BULLISH_TREND_CONTINUATION'

def test_live_safety_blocks_same_symbol_open_position():
    pos=type('Pos',(),{'instrument':'NIFTY'})()
    check=LiveExecutionSafetyV2(Settings({'execution_safety.max_open_positions':2})).evaluate(instrument='NIFTY', strategy_name='bull_call_spread', mode='LIVE', open_positions=[pos])
    assert not check.approved
    assert 'same-symbol' in check.reasons[0]

def test_exit_intelligence_partial_profit():
    plan=AdvancedExitIntelligenceEngine(Settings({'exit_intelligence.partial_profit_trigger':1000})).evaluate_position(position={'unrealized_pnl':1500,'avg_entry':100,'current_price':130,'qty':50})
    assert plan.action == 'PARTIAL_EXIT_AND_TRAIL'
    assert plan.exit_qty_pct == 50.0

def test_real_option_premium_replay(tmp_path: Path):
    opt=tmp_path/'options'; opt.mkdir()
    p=opt/'NIFTY_2026-05-25_option_premiums.csv'
    p.write_text('timestamp,tradingsymbol,strike,option_type,open,high,low,close,bid,ask,oi,iv,delta\n2026-05-25 09:30:00,NIFTYCE,24000,CE,100,105,99,102,101,103,1000,0.2,0.5\n2026-05-25 10:00:00,NIFTYCE,24000,CE,120,125,119,122,121,123,1200,0.22,0.55\n', encoding='utf-8')
    engine=RealOptionPremiumReplayEngine(str(tmp_path), str(tmp_path/'reports'))
    payload=engine.replay_trades(instrument='NIFTY', date='2026-05-25', planned_trades=[{'trade_id':'T1','strategy':'bull_call_spread','entry_time':'2026-05-25 09:30:00','exit_time':'2026-05-25 10:00:00','legs':[{'tradingsymbol':'NIFTYCE','transaction':'BUY','qty':50}]}])
    assert payload['status']=='OK'
    assert payload['summary']['trades']==1
    assert payload['summary']['gross_pnl'] > 0

def test_data_collector_manifest(tmp_path: Path):
    m=HistoricalMarketDataCollector(str(tmp_path)).collect_runtime_snapshot(instrument='NIFTY', spot_candles=[{'date':'2026-05-25 09:15:00','open':1,'high':2,'low':1,'close':2,'volume':10}], decision={'decision_id':'D1'})
    assert m.files
    assert m.status == 'CREATED'

def test_performance_analytics():
    rpt=TradePerformanceAnalytics().build([{'strategy':'a','net_pnl':100,'entry_time':'2026-05-25T09:30:00'},{'strategy':'a','net_pnl':-40,'entry_time':'2026-05-25T10:30:00'}],[{'primary_reject_reason':'LOW_SCORE'}],[])
    assert rpt.summary['profit_factor'] == 2.5
    assert rpt.rejection_reasons[0]['reason'] == 'LOW_SCORE'

def test_adaptive_learning_suggests_after_evidence():
    ev=[{'verdict':'OVER_CONSERVATIVE'} for _ in range(20)]
    check=AdaptiveLearningCalibratorV2(Settings({'adaptive_learning.min_evidence_count':20})).evaluate(mode='PAPER', replay_evidence=ev)
    assert check.metrics['suggestions']
