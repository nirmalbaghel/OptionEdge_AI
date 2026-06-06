import json

from optionedge_ai.decision_truth.latency_profiler import DecisionLatencyProfiler, is_duration_timing_key
from optionedge_ai.orchestration.app_orchestrator import AppOrchestrator
from optionedge_ai.orchestration.scan_deadline_context import ScanDeadlineExceeded
from optionedge_ai.decisioning.operator_display_normalizer import display_strategy, risk_display_fields
from optionedge_ai.contracts.models import PortfolioRiskSnapshot


def test_event_context_stage_does_not_raise_nameerror():
    import optionedge_ai.orchestration.decision_pipeline as dp
    assert hasattr(dp.time, "perf_counter")


def test_pipeline_stage_failure_does_not_emit_completed_ok():
    events = []
    profiler = DecisionLatencyProfiler(
        decision_id="D1",
        symbol="NIFTY",
        mode="PAPER",
        event_sink=events.append,
    )
    try:
        with profiler.stage("event_context"):
            raise NameError("name 'time' is not defined")
    except NameError:
        pass
    failed = [e for e in events if e.get("status") == "DECISION_PIPELINE_STAGE_FAILED"]
    completed = [e for e in events if e.get("status") == "DECISION_PIPELINE_STAGE_COMPLETED"]
    assert failed
    assert completed
    assert completed[-1]["result_status"] == "FAILED"
    assert completed[-1]["stage_terminal_status"] == "FAILED"
    assert completed[-1].get("exception_code") == "CODE_ERROR_EVENT_CONTEXT"
    assert not any(e.get("result_status") == "OK" for e in completed)


def test_stage_lifecycle_single_terminal_status_per_stage():
    events = []
    profiler = DecisionLatencyProfiler("D2", "BANKNIFTY", "PAPER", event_sink=events.append)
    try:
        with profiler.stage("event_context"):
            raise NameError("boom")
    except NameError:
        pass
    terminal = [e for e in events if e.get("status") == "DECISION_PIPELINE_STAGE_COMPLETED" and e.get("stage") == "event_context"]
    assert len(terminal) == 1
    assert terminal[0]["stage_terminal_status"] == "FAILED"


def test_nameerror_exception_reason_code_is_code_error_event_context():
    app = AppOrchestrator.__new__(AppOrchestrator)
    assert app._pipeline_exception_code("event_context", NameError("missing time")) == "CODE_ERROR_EVENT_CONTEXT"
    assert app._pipeline_exception_code("snapshot_fetch", RuntimeError("x")) == "STAGE_RUNTIME_EXCEPTION"
    assert app._pipeline_exception_code("market_prediction", ScanDeadlineExceeded("market_prediction", 0.0)) == "SCAN_DEADLINE_EXCEEDED"


def test_scan_deadline_exception_is_timeout_truth_not_code_error():
    app = AppOrchestrator.__new__(AppOrchestrator)
    app._current_cycle_id = 123
    app._enqueue_post_decision_lifecycle_event = lambda *args, **kwargs: None
    app._ids = lambda decision: {"decision_id": decision.decision_id, "trade_id": "NO_TRADE"}
    decision = app._pipeline_exception_decision("NIFTY", "market_prediction", ScanDeadlineExceeded("market_prediction", 0.0), {})
    assert decision.primary_reject_reason.startswith("SCAN_DEADLINE_EXCEEDED")
    assert "code/runtime exception" not in decision.human_explanation
    assert decision.decision_intelligence["scan_timeout"] is True
    assert decision.decision_intelligence["pipeline_stage_exception"] is False
    assert decision.decision_intelligence["pipeline_exception_code"] == "SCAN_DEADLINE_EXCEEDED"
    assert decision.decision_intelligence["is_code_error"] is False
    assert decision.decision_truth["decision_status"] == "NOT_CREATED_DUE_TO_SCAN_DEADLINE"


def test_scan_deadline_profiler_failure_emits_timeout_code():
    events = []
    profiler = DecisionLatencyProfiler("D3", "NIFTY", "PAPER", event_sink=events.append)
    try:
        with profiler.stage("market_prediction"):
            raise ScanDeadlineExceeded("market_prediction", 0.0)
    except ScanDeadlineExceeded:
        pass
    failed = [e for e in events if e.get("status") == "DECISION_PIPELINE_STAGE_FAILED"]
    assert failed[-1]["exception_class"] == "ScanDeadlineExceeded"
    assert failed[-1]["exception_code"] == "SCAN_DEADLINE_EXCEEDED"


def test_event_context_is_registered_as_duration_stage():
    assert is_duration_timing_key("event_context", 12.0) is True


def test_event_context_stage_failure_becomes_pipeline_stage_exception_not_scan_timeout(monkeypatch):
    app = AppOrchestrator.__new__(AppOrchestrator)
    app._current_cycle_id = 123
    app._enqueue_post_decision_lifecycle_event = lambda *args, **kwargs: None
    app._ids = lambda decision: {"decision_id": decision.decision_id, "trade_id": "NO_TRADE"}
    decision = app._pipeline_exception_decision("NIFTY", "event_context", NameError("name 'time' is not defined"), {})
    assert decision.primary_reject_reason.startswith("PIPELINE_STAGE_EXCEPTION")
    assert "SCAN_TIMEOUT" not in decision.primary_reject_reason
    intel = decision.decision_intelligence
    assert intel["pipeline_exception_code"] == "CODE_ERROR_EVENT_CONTEXT"
    assert intel["scan_timeout"] is False
    assert decision.decision_truth["trading_reason_code"] == "CODE_ERROR_EVENT_CONTEXT"


def test_scan_timeout_reserved_for_actual_timeout_not_code_exception():
    app = AppOrchestrator.__new__(AppOrchestrator)
    app._current_cycle_id = 123
    app._enqueue_post_decision_lifecycle_event = lambda *args, **kwargs: None
    app._ids = lambda decision: {"decision_id": decision.decision_id, "trade_id": "NO_TRADE"}
    exc_decision = app._pipeline_exception_decision("NIFTY", "event_context", NameError("missing time"), {})
    timeout_decision = app._timeout_decision("NIFTY", 8.0, "snapshot_fetch", {"stage_timings_ms": {"snapshot_fetch": 9000}})
    assert exc_decision.decision_intelligence.get("scan_timeout") is False
    assert timeout_decision.decision_intelligence.get("scan_timeout") is True
    assert timeout_decision.primary_reject_reason.startswith("SCAN_TIMEOUT")


def test_cycle_sla_degraded_when_child_symbol_breached():
    agg = AppOrchestrator._aggregate_cycle_sla_status({"NIFTY": {"sla_status": "BREACHED"}, "BANKNIFTY": {"sla_status": "OK"}}, 7.0, 180.0)
    assert agg["cycle_elapsed_status"] == "OK"
    assert agg["cycle_sla_status"] == "DEGRADED_CHILD_BREACHES"
    assert agg["child_symbol_breach_count"] == 1


def test_cycle_sla_failed_or_degraded_when_child_symbol_exception():
    agg = AppOrchestrator._aggregate_cycle_sla_status({"NIFTY": {"sla_status": "SLOW", "primary_reject_reason": "PIPELINE_STAGE_EXCEPTION: CODE_ERROR_EVENT_CONTEXT"}}, 3.0, 180.0)
    assert agg["cycle_sla_status"] == "FAILED_CHILD_EXCEPTION"
    assert agg["child_symbol_exception_count"] == 1


def test_cycle_sla_breached_when_all_child_symbols_breached():
    agg = AppOrchestrator._aggregate_cycle_sla_status({"NIFTY": {"sla_status": "BREACHED"}, "BANKNIFTY": {"sla_status": "BREACHED"}}, 7.0, 180.0)
    assert agg["cycle_sla_status"] == "BREACHED_CHILD_SCANS"
    assert agg["child_symbol_breach_count"] == 2


def test_cycle_sla_ok_only_when_cycle_and_children_ok():
    agg = AppOrchestrator._aggregate_cycle_sla_status({"NIFTY": {"sla_status": "OK"}, "BANKNIFTY": {"sla_status": "OK"}}, 7.0, 180.0)
    assert agg["cycle_sla_status"] == "OK"


def test_console_result_selected_strategy_none_display_safe():
    assert display_strategy(None) == "Blocked before strategy selection"
    assert display_strategy("None") == "Blocked before strategy selection"


def test_console_result_not_evaluated_capital_not_zero_truth():
    fields = risk_display_fields(PortfolioRiskSnapshot.not_evaluated("PRE_STRATEGY_BLOCK"))
    assert fields["risk_evaluation_status"] == "NOT_EVALUATED"
    assert fields["capital_available_display"] == "NOT_EVALUATED"
    assert fields["capital_available_is_truth"] is False


def test_exception_truth_serializes_to_dashboard_report_console():
    app = AppOrchestrator.__new__(AppOrchestrator)
    app._current_cycle_id = "C1"
    app._enqueue_post_decision_lifecycle_event = lambda *args, **kwargs: None
    app._ids = lambda decision: {"decision_id": decision.decision_id, "trade_id": "NO_TRADE"}
    decision = app._pipeline_exception_decision("BANKNIFTY", "event_context", NameError("name 'time' is not defined"), {})
    payload = app._decision_summary_record(decision)
    json.dumps(payload, default=str)
    assert payload["selected_strategy_display"] == "Blocked before strategy selection"
    assert payload["risk_evaluation_status"] == "NOT_EVALUATED"
    assert payload["capital_truth_status"] == "NOT_EVALUATED"
    assert payload["capital_available_display"] != 0.0
