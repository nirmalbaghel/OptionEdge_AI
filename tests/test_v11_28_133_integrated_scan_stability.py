from datetime import datetime

from optionedge_ai.decision_truth.latency_profiler import DecisionLatencyProfiler
from optionedge_ai.contracts.enums import DecisionStatus, MarketRegime
from optionedge_ai.contracts.models import StrategyDecision, RegimeSnapshot
from optionedge_ai.orchestration.app_orchestrator import AppOrchestrator


def test_regression_timeout_risk_still_blocked():
    app = AppOrchestrator.__new__(AppOrchestrator)
    decision = app._timeout_decision("NIFTY", 8.0, "POST_DECISION_SUMMARY_QUEUE", {"stage_timings_ms": {"snapshot_fetch": 1000.0}})
    assert decision.risk_snapshot.approved is False
    assert decision.risk_snapshot.action == "BLOCK"
    assert decision.rejection_stage == "SCAN_SLA_WATCHDOG"


def test_profiler_finish_excludes_metadata_from_slowest_stage():
    p = DecisionLatencyProfiler(decision_id="D", symbol="NIFTY", mode="PAPER")
    p.mark("snapshot_fetch", 1200.0)
    p.mark("snapshot_provider.selected_atm_strike", 23450.0)
    summary = p.finish()
    assert summary.slowest_stage == "snapshot_fetch"
    assert summary.slowest_stage_ms == 1200.0
