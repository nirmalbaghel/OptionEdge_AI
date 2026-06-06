from optionedge_ai.decision_truth.latency_profiler import DecisionLatencyProfiler
from optionedge_ai.orchestration.app_orchestrator import AppOrchestrator


def test_stage_events_include_cycle_for_market_hour_traceability():
    events = []
    profiler = DecisionLatencyProfiler(
        decision_id="DEC-CYCLE",
        symbol="NIFTY",
        mode="PAPER",
        cycle=7,
        event_sink=events.append,
        console_trace_enabled=False,
    )
    with profiler.stage("PLAYBOOK_CLASSIFIER"):
        pass
    assert events
    assert all(e.get("cycle") == 7 for e in events)
    assert any(e["status"] == "DECISION_PIPELINE_STAGE_STARTED" for e in events)
    assert any(e["status"] == "DECISION_PIPELINE_STAGE_COMPLETED" for e in events)


def test_timeout_payload_preserves_in_progress_stage_timing():
    app = AppOrchestrator.__new__(AppOrchestrator)
    app._active_symbol_stage = {}
    app._symbol_stage_diagnostics = {}
    app._current_cycle_id = 3
    app._record_stage_event("NIFTY", {"status": "DECISION_PIPELINE_STAGE_STARTED", "stage": "CHART_ENGINE", "cycle": 3})
    diag = app._symbol_stage_diagnostics["NIFTY"]
    assert diag["active_stage"] == "CHART_ENGINE"
    assert diag["cycle"] == 3
    assert "CHART_ENGINE" in diag["stage_started_monotonic"]
