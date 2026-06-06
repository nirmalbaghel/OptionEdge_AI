from optionedge_ai.orchestration.app_orchestrator import AppOrchestrator


def test_timeout_decision_is_blocked_not_approved_and_preserves_timings():
    app = AppOrchestrator.__new__(AppOrchestrator)
    diagnostics = {
        "stage_timings_ms": {"snapshot_fetch": 500.0, "chart_engine_in_progress_ms": 8000.0},
        "last_completed_stage": "snapshot_fetch",
        "completed_stages": ["snapshot_fetch"],
        "skipped_stages": ["candidate_ai_shadow"],
        "failed_stages": [],
        "slowest_stage": "chart_engine_in_progress_ms",
        "slowest_stage_ms": 8000.0,
    }
    decision = app._timeout_decision("NIFTY", 8.0, "CHART_ENGINE", diagnostics)
    assert decision.risk_snapshot.approved is False
    assert decision.risk_snapshot.action == "BLOCK"
    assert decision.rejection_stage == "SCAN_SLA_WATCHDOG"
    assert decision.decision_intelligence["final_trade_status"] == "BLOCKED_TIMEOUT"
    assert decision.decision_intelligence["selected_strategy_source"] == "TIMEOUT_NONE"
    assert decision.decision_intelligence["snapshot_stage_timings_ms"]["snapshot_fetch"] == 500.0
    assert decision.decision_intelligence["decision_latency_summary"]["slowest_stage"] == "chart_engine_in_progress_ms"
