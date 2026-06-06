from __future__ import annotations

from optionedge_ai.orchestration.app_orchestrator import AppOrchestrator
from optionedge_ai.validation.runtime_evidence_validator import validate_runtime_events


def test_stage_tracker_isolated_by_decision_id():
    app = AppOrchestrator.__new__(AppOrchestrator)
    app._active_symbol_stage = {}
    app._symbol_stage_diagnostics = {}
    app._symbol_stage_diagnostics_by_decision = {}
    app._current_cycle_id = 1

    app._record_stage_event("NIFTY", {"status": "DECISION_PIPELINE_STARTED", "symbol": "NIFTY", "decision_id": "D1", "stage": "DECISION_PIPELINE_RUN_ONCE", "cycle": 1})
    app._record_stage_event("NIFTY", {"status": "DECISION_PIPELINE_STAGE_STARTED", "symbol": "NIFTY", "decision_id": "D1", "stage": "snapshot_fetch", "cycle": 1})
    app._record_stage_event("NIFTY", {"status": "DECISION_PIPELINE_STAGE_COMPLETED", "symbol": "NIFTY", "decision_id": "D1", "stage": "snapshot_fetch", "elapsed_ms": 100.0, "cycle": 1})

    app._record_stage_event("NIFTY", {"status": "DECISION_PIPELINE_STARTED", "symbol": "NIFTY", "decision_id": "D2", "stage": "DECISION_PIPELINE_RUN_ONCE", "cycle": 1})
    app._record_stage_event("NIFTY", {"status": "DECISION_PIPELINE_STAGE_STARTED", "symbol": "NIFTY", "decision_id": "D2", "stage": "volatility", "cycle": 1})

    diag = app._symbol_stage_diagnostics["NIFTY"]
    assert diag["decision_id"] == "D2"
    assert diag.get("completed_stages") == []
    assert app._active_symbol_stage["NIFTY"] == "volatility"


def test_watchdog_timeout_stage_order_consistent():
    app = AppOrchestrator.__new__(AppOrchestrator)
    completed, warning = app._stage_ordered_prefix(["snapshot_fetch", "chart_intelligence", "DECISION_PIPELINE_TOTAL"], "volatility")
    assert completed == ["snapshot_fetch"]
    assert warning


def test_runtime_validator_catches_stage_tracker_leak():
    report = validate_runtime_events([
        {"status": "DASHBOARD_SERVER_STARTED_BACKGROUND"},
        {"status": "CONTINUOUS_STARTED"},
        {"status": "CYCLE_STARTED", "cycle": 1},
        {"status": "PARALLEL_SYMBOL_SCAN_STARTED", "cycle": 1},
        {"status": "LIVE_SNAPSHOT_STAGE_COMPLETED"},
        {"status": "DECISION_PIPELINE_STAGE_STARTED"},
        {"status": "DECISION_PIPELINE_STAGE_COMPLETED"},
        {"status": "SYMBOL_SCAN_TIMEOUT_BREACHED", "instrument": "NIFTY", "cycle": 1, "active_stage": "volatility", "completed_stages": ["snapshot_fetch", "chart_intelligence", "DECISION_PIPELINE_TOTAL"], "stage_timings_ms": {"snapshot_fetch": 3000}, "risk_action_after_timeout": "BLOCK"},
    ])
    assert any(f.check == "stage_tracker_consistency" and f.status == "FAIL" for f in report.findings)
