from __future__ import annotations

from optionedge_ai.validation.runtime_evidence_validator import validate_runtime_events


def test_runtime_validator_catches_queue_work_mislabel():
    report = validate_runtime_events([
        {"status": "DASHBOARD_SERVER_STARTED_BACKGROUND"}, {"status": "CONTINUOUS_STARTED"}, {"status": "CYCLE_STARTED", "cycle": 1},
        {"status": "PARALLEL_SYMBOL_SCAN_STARTED", "cycle": 1}, {"status": "LIVE_SNAPSHOT_STAGE_COMPLETED"},
        {"status": "DECISION_PIPELINE_STAGE_STARTED"}, {"status": "DECISION_PIPELINE_STAGE_COMPLETED"},
        {"status": "POST_DECISION_QUEUE_ENQUEUE_STARTED"}, {"status": "POST_DECISION_QUEUE_ENQUEUE_COMPLETED"},
        {"status": "SYMBOL_SCAN_COMPLETED", "instrument": "NIFTY", "cycle": 1, "elapsed_seconds": 4.0, "sla_status": "OK", "stage_timings_ms": {"snapshot_fetch": 1000}},
    ])
    assert any(f.check == "post_decision_queue_semantics" and f.status == "FAIL" for f in report.findings)


def test_runtime_validator_catches_kill_switch_hot_path():
    report = validate_runtime_events([
        {"status": "DASHBOARD_SERVER_STARTED_BACKGROUND"}, {"status": "CONTINUOUS_STARTED"}, {"status": "CYCLE_STARTED", "cycle": 1},
        {"status": "PARALLEL_SYMBOL_SCAN_STARTED", "cycle": 1}, {"status": "LIVE_SNAPSHOT_STAGE_COMPLETED"},
        {"status": "DECISION_PIPELINE_STAGE_STARTED"}, {"status": "DECISION_PIPELINE_STAGE_COMPLETED"},
        {"status": "SYMBOL_SCAN_COMPLETED", "instrument": "NIFTY", "cycle": 1, "elapsed_seconds": 9.0, "sla_status": "BREACHED", "timeout_breached": True, "active_stage_on_timeout": "KILL_SWITCH_LOG_WRITE", "stage_timings_ms": {"symbol_scan_elapsed_ms": 9000}},
    ])
    assert any(f.check == "kill_switch_hot_path_absent" and f.status == "FAIL" for f in report.findings)


def test_synthetic_good_log_passes_core_v134_checks():
    events = [
        {"status": "DASHBOARD_SERVER_STARTED_BACKGROUND"}, {"status": "CONTINUOUS_STARTED"},
        {"status": "CYCLE_STARTED", "cycle": 1}, {"status": "PARALLEL_SYMBOL_SCAN_STARTED", "cycle": 1},
        {"status": "LIVE_SNAPSHOT_STAGE_COMPLETED"}, {"status": "DECISION_PIPELINE_STAGE_STARTED"},
        {"status": "DECISION_PIPELINE_STAGE_COMPLETED"}, {"status": "POST_DECISION_QUEUE_ACCEPTED"},
        {"status": "SYMBOL_SCAN_COMPLETED", "instrument": "NIFTY", "cycle": 1, "elapsed_seconds": 4.2, "sla_status": "OK", "timeout_breached": False, "stage_timings_ms": {"snapshot_fetch": 1200, "chart_intelligence": 200}},
        {"status": "SYMBOL_SCAN_COMPLETED", "instrument": "BANKNIFTY", "cycle": 1, "elapsed_seconds": 4.5, "sla_status": "OK", "timeout_breached": False, "stage_timings_ms": {"snapshot_fetch": 1300, "chart_intelligence": 250}},
    ]
    report = validate_runtime_events(events)
    assert report.overall_status == "PASS"
