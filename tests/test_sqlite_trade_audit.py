from datetime import datetime
import sqlite3

from optionedge_ai.contracts.enums import TradingMode, OptionType, TransactionType, OrderType, MarketRegime, DecisionStatus
from optionedge_ai.contracts.models import (
    OptionLeg, TradeLogRecord, StrategyDecision, RegimeSnapshot, RiskRewardResult,
    ExecutionPlan, EntrySignal, ExitPlan, PortfolioRiskSnapshot, ChartIntelligenceSnapshot
)
from optionedge_ai.logging_store.sqlite_trade_store import SqliteTradeAuditStore


def test_sqlite_trade_audit_records_trade_context(tmp_path):
    db = tmp_path / 'trades.db'
    store = SqliteTradeAuditStore(f'sqlite:///{db}', True)
    leg = OptionLeg('BANKNIFTY', '2026-05-21', 44000, OptionType.CE, TransactionType.BUY, 15, price=120.5, delta=0.52, gamma=0.01, theta=-12.0, vega=8.0, tradingsymbol='BANKNIFTY26MAY44000CE')
    rr = RiskRewardResult(2500, 1000, 2.5, [43880, 44250], 0.55, 400, True, 'ok', net_expected_value=350)
    plan = ExecutionPlan(TradingMode.PAPER, 'bull_call_spread', 'BANKNIFTY', [leg], OrderType.LIMIT, 'MIS', EntrySignal(True, 'LIMIT', 120.5, 90, 180, None, 'test'), rr, exit_plan=ExitPlan(), decision_id='DEC-1')
    trade = TradeLogRecord('TRD-1', datetime.now(), 'BANKNIFTY', 'bull_call_spread', TradingMode.PAPER, [leg], 120.5, 90, 180, 15, 2.5, 'PAPER_OPEN', decision_id='DEC-1', snapshot_id='MS-1')
    decision = StrategyDecision(datetime.now(), DecisionStatus.APPROVED, 'BANKNIFTY', 'bull_call_spread', 88.0, RegimeSnapshot(datetime.now(), MarketRegime.TREND_UP, 82, 80, 20, 40, 10, time_segment='MORNING'), [], None, rr, plan, ['unit-test'], decision_id='DEC-1', market_snapshot_id='MS-1', option_chain_snapshot_id='OC-1', risk_snapshot=PortfolioRiskSnapshot(net_delta=7.8, net_gamma=0.15), chart_snapshot=ChartIntelligenceSnapshot(datetime.now(), 'BANKNIFTY', final_direction='BULLISH', chart_score=72, confidence=0.8))
    tid = store.record_trade(decision, trade)
    assert tid == 'TRD-1'
    con = sqlite3.connect(db)
    assert con.execute('select count(*) from trade_audit').fetchone()[0] == 1
    assert con.execute('select count(*) from trade_legs').fetchone()[0] == 1
    assert con.execute('select count(*) from trade_decision_context').fetchone()[0] == 1
    assert con.execute('select count(*) from trade_learning_features').fetchone()[0] == 1
    row = con.execute('select decision_id, snapshot_id, schema_version, chart_direction from trade_audit').fetchone()
    assert row[0] == 'DEC-1'
    assert row[1] == 'MS-1'
    assert row[2]
    assert row[3] == 'BULLISH'
