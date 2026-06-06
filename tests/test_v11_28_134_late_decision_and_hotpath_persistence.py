from __future__ import annotations

from datetime import datetime
from optionedge_ai.orchestration.app_orchestrator import AppOrchestrator
from optionedge_ai.contracts.enums import DecisionStatus, MarketRegime
from optionedge_ai.contracts.models import StrategyDecision, RegimeSnapshot


class _Logs:
    def __init__(self):
        self.rows = []
    def log(self, category, payload):
        self.rows.append((category, payload))

class _Executor:
    def __init__(self):
        self.tasks = []
    def submit(self, fn):
        self.tasks.append(fn)
        class _F: pass
        return _F()


def _decision():
    return StrategyDecision(
        timestamp=datetime.now(), status=DecisionStatus.NO_TRADE, instrument="NIFTY", selected_strategy=None,
        final_score=0.0, regime=RegimeSnapshot(datetime.now(), MarketRegime.NO_TRADE, 0,0,0,0,0), candidates=[],
        strike_selection=None, risk_reward=None, execution_plan=None, reasons=["TEST"], decision_id="D-LATE",
        primary_reject_reason="TEST_REASON", decision_intelligence={"decision_latency_summary": {"total_ms": 9001, "slowest_stage": "snapshot_fetch", "slowest_stage_ms": 4000}}
    )


def test_late_decision_preserved_non_executable():
    app = AppOrchestrator.__new__(AppOrchestrator)
    app._current_cycle_id = 7
    app._timed_out_symbol_scans = {"NIFTY": {"cycle": 7, "decision_id": "D-LATE"}}
    app._late_decisions_after_timeout = {}
    app.logs = _Logs()
    d = _decision()
    assert app._decision_late_timeout_record("NIFTY", d)
    app._capture_late_decision_after_timeout("NIFTY", d)
    rec = app._late_decisions_after_timeout["NIFTY"]
    assert rec["pipeline_completed_late"] is True
    assert rec["late_decision_not_trusted_reason"] == "SLA_BREACHED_LATE_RESULT"


def test_post_decision_queue_accept_is_immediate_and_background_separate():
    app = AppOrchestrator.__new__(AppOrchestrator)
    app._post_decision_executor = _Executor()
    app.logs = _Logs()
    d = _decision()
    app._enqueue_no_execution_post_decision(d, {"decision_id": "D-LATE", "trade_id": "NO_TRADE"})
    assert len(app._post_decision_executor.tasks) == 1
    assert not any(row[1].get("status") == "POST_DECISION_QUEUE_ENQUEUE_FAILED" for row in app.logs.rows)


def test_kill_switch_log_write_not_hot_path():
    app = AppOrchestrator.__new__(AppOrchestrator)
    app._post_decision_executor = _Executor()
    app.logs = _Logs()
    app._enqueue_kill_switch_audit({"approved": True}, "NIFTY")
    assert len(app._post_decision_executor.tasks) == 1
