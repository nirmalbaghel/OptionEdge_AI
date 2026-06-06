from optionedge_ai.institutional_live_safety import InstitutionalLiveSafetyOrchestrator
from optionedge_ai.institutional_live_safety.strategy_edge_score_engine import StrategyEdgeScoreEngine
from optionedge_ai.institutional_live_safety.data_quality_gate_v2 import PreTradeDataQualityGate
from optionedge_ai.institutional_live_safety.broker_reconciliation_v2 import BrokerReconciliationV2
from optionedge_ai.institutional_live_safety.loss_prevention_intelligence import LossPreventionIntelligence


def test_strategy_edge_scores_closed_trades():
    trades = [
        {"instrument":"NIFTY", "strategy":"bull_call_spread", "net_pnl": 900, "entry_time":"2026-05-25T10:10:00", "regime":"TREND"},
        {"instrument":"NIFTY", "strategy":"bull_call_spread", "net_pnl": -300, "entry_time":"2026-05-25T11:10:00", "regime":"CHOP"},
        {"instrument":"NIFTY", "strategy":"bull_call_spread", "net_pnl": 700, "entry_time":"2026-05-25T10:40:00", "regime":"TREND"},
    ]
    rows = StrategyEdgeScoreEngine({"min_trades_for_enable": 2}).evaluate(trades, symbol="NIFTY")
    assert rows
    assert rows[0]["strategy"] == "bull_call_spread"
    assert rows[0]["win_rate_pct"] > 60
    assert rows[0]["edge_score"] > 0


def test_data_quality_gate_blocks_wide_spread():
    gate = PreTradeDataQualityGate({"max_spread_pct": 1.0})
    out = gate.evaluate([], [{"instrument":"BANKNIFTY", "spread_pct": 2.2}], [], symbol="BANKNIFTY")
    assert out["overall_status"] == "BLOCK"
    assert any(c["name"] == "Spread Quality" for c in out["checks"])


def test_broker_reconciliation_detects_missing_position():
    recon = BrokerReconciliationV2()
    out = recon.evaluate([{"instrument":"NIFTY", "trade_id":"T1", "qty":50}], [], [], symbol="NIFTY")
    assert out["summary"]["status"] == "BLOCK"
    assert out["diffs"][0]["type"] == "BROKER_POSITION_MISSING"


def test_loss_prevention_blocks_bad_day():
    lp = LossPreventionIntelligence({"max_losses_per_day":2, "max_daily_loss":-500})
    out = lp.evaluate([
        {"instrument":"NIFTY", "net_pnl":-300},
        {"instrument":"NIFTY", "net_pnl":-250},
    ], [], [], symbol="NIFTY")
    assert out["status"] == "BLOCK"
    assert out["next_trade_allowed"] == "NO"


def test_orchestrator_builds_all_dashboard_pages():
    orch = InstitutionalLiveSafetyOrchestrator({})
    pages = orch.build_dashboard_pages(
        symbol="NIFTY",
        start="2026-05-25",
        end="2026-05-25",
        mode="PAPER",
        data={"data_quality_events":[], "websocket_recovery":[]},
        trades=[{"instrument":"NIFTY", "strategy":"debit_spread", "net_pnl":600}],
        closed_trades=[{"instrument":"NIFTY", "strategy":"debit_spread", "net_pnl":600}],
        decisions=[{"instrument":"NIFTY", "status":"NO_TRADE", "primary_reject_reason":"premium risk high"}],
        candidates=[{"instrument":"NIFTY", "candidate_strategy":"debit_spread", "trade_quality_score":82}],
        open_positions=[],
        executions=[],
        alerts=[],
        backtest_reports=[],
    )
    required = [
        "dashboard_context_v2",
        "strategy_edge_validation",
        "pre_trade_data_quality_gate",
        "broker_reconciliation_v2",
        "realistic_option_execution",
        "loss_prevention_intelligence",
        "telegram_advanced_approval",
        "post_session_learning_review",
        "kill_switch_command_center",
    ]
    for key in required:
        assert key in pages
