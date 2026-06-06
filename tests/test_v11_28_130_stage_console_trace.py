import time
from datetime import datetime

from optionedge_ai.decision_truth.latency_profiler import DecisionLatencyProfiler
from optionedge_ai.orchestration.app_orchestrator import AppOrchestrator


class DummySettings:
    def __init__(self, data=None):
        self.data = data or {}

    def get(self, key, default=None):
        return self.data.get(key, default)


def test_decision_latency_profiler_emits_stage_events_and_partial_timeout_context():
    events = []
    profiler = DecisionLatencyProfiler(
        decision_id="DEC-TEST",
        symbol="NIFTY",
        mode="PAPER",
        event_sink=events.append,
        console_trace_enabled=False,
        stage_warn_threshold_ms=1,
    )
    with profiler.stage("REGIME_CLASSIFIER"):
        time.sleep(0.002)
    profiler.start_stage("CHART_ENGINE")
    time.sleep(0.001)
    partial = profiler.partial_summary()
    assert any(e["status"] == "DECISION_PIPELINE_STAGE_STARTED" for e in events)
    assert any(e["status"] == "DECISION_PIPELINE_STAGE_COMPLETED" for e in events)
    assert any(e["status"] == "DECISION_PIPELINE_STAGE_SLOW" for e in events)
    assert partial["active_stage"] == "CHART_ENGINE"
    assert partial["last_completed_stage"] == "REGIME_CLASSIFIER"
    assert partial["stage_timings_ms"]
    assert "CHART_ENGINE_in_progress_ms" in partial["stage_timings_ms"]


def test_orchestrator_records_stage_events_for_timeout_diagnostics():
    app = AppOrchestrator.__new__(AppOrchestrator)
    app._active_symbol_stage = {}
    app._symbol_stage_diagnostics = {}
    app._record_stage_event("NIFTY", {"status": "DECISION_PIPELINE_STAGE_STARTED", "stage": "CHART_ENGINE", "timestamp": datetime.now().isoformat()})
    app._record_stage_event("NIFTY", {"status": "DECISION_PIPELINE_STAGE_COMPLETED", "stage": "REGIME_CLASSIFIER", "elapsed_ms": 42.0, "timestamp": datetime.now().isoformat()})
    assert app._active_symbol_stage["NIFTY"] == "BETWEEN_STAGES"
    assert app._symbol_stage_diagnostics["NIFTY"]["last_completed_stage"] == "REGIME_CLASSIFIER"
    diag = app._symbol_stage_diagnostics["NIFTY"]
    assert diag["last_completed_stage"] == "REGIME_CLASSIFIER"
    assert diag["stage_timings_ms"]["REGIME_CLASSIFIER"] == 42.0
