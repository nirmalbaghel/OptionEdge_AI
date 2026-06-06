from optionedge_ai.data.market_data_quality_guard import MarketDataQualityGuard
from optionedge_ai.data.reliable_market_data_recorder import ReliableMarketDataRecorder
from optionedge_ai.execution.live_execution_hardening import LiveExecutionHardeningGuard
from optionedge_ai.position_management.trade_lifecycle_intelligence import TradeLifecycleIntelligence
from optionedge_ai.risk.capital.small_capital_growth_mode import SmallCapitalGrowthMode
from optionedge_ai.learning.controlled_learning_engine import ControlledLearningEngine
from optionedge_ai.analytics.strategy_quality_ranking import StrategyQualityRanking
from optionedge_ai.notifications.telegram_daily_report import TelegramDailyReportBuilder
from optionedge_ai.production.production_health_check import ProductionHealthCheck


def test_data_quality_detects_duplicates_and_missing():
    g=MarketDataQualityGuard(stale_seconds=999999)
    rows=[{'timestamp':'2026-05-25T09:15:00','open':1,'high':2,'low':1,'close':2},{'timestamp':'2026-05-25T09:15:00','open':1,'high':2,'low':1,'close':2},{'timestamp':'2026-05-25T09:20:00','open':2,'high':3,'low':2,'close':3}]
    r=g.inspect_candles('NIFTY','1m',rows)
    assert r['snapshot']['duplicate_ticks']>=1
    assert r['snapshot']['missing_candles']>=1


def test_live_execution_blocks_daily_loss():
    g=LiveExecutionHardeningGuard(max_daily_loss=100)
    d=g.pre_order_check(mode='LIVE', daily_pnl=-150, broker_connected=True)
    assert not d.approved and d.action=='BLOCK_ORDER'


def test_small_capital_blocks_naked_and_big_loss():
    d=SmallCapitalGrowthMode().decide(capital=50000,strategy='short_straddle',risk_type='UNDEFINED_RISK',estimated_max_loss=2000,naked_selling=True)
    assert not d.approved
    assert d.capital_mode=='SMALL_CAPITAL'


def test_lifecycle_profit_protection():
    d=TradeLifecycleIntelligence().post_entry_monitor({'trade_id':'T1','net_pnl':200,'risk_amount':100,'entry_price':50})
    assert d.action=='BOOK_PARTIAL_AND_TRAIL'


def test_controlled_learning_live_requires_approval():
    s=ControlledLearningEngine().analyze([{'reason':'missed lunch continuation below threshold'}],[],mode='LIVE')
    assert any(x['requires_user_approval'] for x in s if x['parameter']!='no_change')


def test_strategy_ranking():
    r=StrategyQualityRanking().rank([{'strategy':'bull_call_spread','net_pnl':100},{'strategy':'bear_put_spread','net_pnl':-50}],[])
    assert r['ranking']


def test_telegram_daily_report_text():
    t=TelegramDailyReportBuilder().build_text(trades=[{'net_pnl':850}],rejected=[{},{}],date='2026-05-25')
    assert 'Net P&L' in t and 'Rejected trades: 2' in t


def test_production_health_runs():
    h=ProductionHealthCheck().run()
    assert 'health_score' in h and h['checks']
