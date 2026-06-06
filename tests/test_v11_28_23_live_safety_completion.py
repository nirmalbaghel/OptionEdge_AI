from optionedge_ai.institutional_live_safety import (
    InstitutionalLiveSafetyOrchestrator,
    OrderLifecycleStateMachine,
    ChartSnapshotRenderer,
    EventRiskCalendar,
)
from optionedge_ai.institutional_live_safety.option_execution_realism import RealisticOptionFillSimulator
from optionedge_ai.institutional_live_safety.strategy_edge_score_engine import StrategyEdgeScoreEngine
from optionedge_ai.institutional_live_safety.telegram_advanced_approval import TelegramAdvancedApprovalBuilder


def test_regime_wise_edge_matrix_is_explicit():
    trades = [
        {"instrument":"NIFTY","strategy":"Bull Call Spread","net_pnl":500,"entry_time":"2026-05-25T09:30:00","regime":"TREND"},
        {"instrument":"NIFTY","strategy":"Bull Call Spread","net_pnl":300,"entry_time":"2026-05-25T10:30:00","regime":"TREND"},
        {"instrument":"NIFTY","strategy":"Bull Call Spread","net_pnl":-250,"entry_time":"2026-05-25T12:30:00","regime":"CHOP"},
    ]
    matrix = StrategyEdgeScoreEngine({"min_regime_trades":1}).regime_matrix(trades, "NIFTY")
    assert {r["regime"] for r in matrix} == {"TREND", "CHOP"}
    assert any(r["verdict"] == "ENABLE_IN_REGIME" for r in matrix)


def test_order_lifecycle_blocks_filled_without_protection():
    payload = OrderLifecycleStateMachine({"require_sl_target_for_live": True}).evaluate(
        executions=[{"instrument":"BANKNIFTY","order_id":"O1","trade_id":"T1","status":"FILLED","qty":15,"filled_qty":15}],
        orders=[], positions=[], symbol="BANKNIFTY")
    assert payload["summary"]["status"] == "BLOCK"
    assert payload["orders"][0]["protection_status"] == "MISSING"


def test_option_path_estimator_detects_ambiguous_intrabar_hit():
    sim = RealisticOptionFillSimulator({"default_stop_loss_pct":10,"default_target_pct":10})
    path = sim.estimate_path([{"open":100,"high":112,"low":88,"close":101,"timestamp":"09:20"}], entry_price=100)
    assert path["status"] == "AMBIGUOUS_SL_TARGET"
    assert path["conservative_result"] == "STOP_LOSS_FIRST"


def test_telegram_actions_reduce_qty_and_mute_setup(tmp_path):
    b = TelegramAdvancedApprovalBuilder({"reduced_qty_pct":50,"mute_store_path":str(tmp_path/"muted.json")})
    decision = {"instrument":"NIFTY","strategy":"Bull Call Spread","direction":"BULLISH"}
    reduced = b.interpret_action("REDUCE_QTY", decision)
    muted = b.interpret_action("MUTE_SETUP", decision)
    assert reduced["quantity_multiplier"] == 0.5
    assert muted["status"] == "MUTED"


def test_chart_snapshot_renderer_creates_svg(tmp_path):
    r = ChartSnapshotRenderer(tmp_path).render_svg("NIFTY", [{"open":100,"high":110,"low":95,"close":108}])
    assert r["status"] == "CREATED"
    assert r["snapshot_path"].endswith(".svg")


def test_event_calendar_flags_high_impact(tmp_path):
    f = tmp_path/"events.csv"
    f.write_text("date,event,severity,symbol\n2026-05-25,RBI policy,HIGH,NIFTY\n", encoding="utf-8")
    out = EventRiskCalendar({"calendar_paths":[str(f)]}).evaluate([], [], "NIFTY", "2026-05-25")
    assert out["status"] in {"WARN", "BLOCK"}
    assert "RBI" in out["event_flags"]


def test_orchestrator_exposes_completion_pages(tmp_path):
    orch = InstitutionalLiveSafetyOrchestrator({"chart_snapshot_dir": str(tmp_path), "telegram_advanced_approval":{"mute_store_path":str(tmp_path/"mute.json")}})
    pages = orch.build_dashboard_pages(
        symbol="NIFTY", start="2026-05-25", end="2026-05-25", mode="PAPER",
        data={"manual_events":[{"date":"2026-05-25","event":"EXPIRY","severity":"HIGH"}], "chart_events":[{"open":100,"high":110,"low":99,"close":105}]},
        trades=[], closed_trades=[], decisions=[], candidates=[], open_positions=[], executions=[], alerts=[], backtest_reports=[])
    assert "order_lifecycle_state_machine" in pages
    assert "chart_snapshot" in pages
    assert "regime_matrix" in pages["strategy_edge_validation"]
