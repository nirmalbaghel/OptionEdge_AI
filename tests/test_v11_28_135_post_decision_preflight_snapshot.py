from types import SimpleNamespace
import time


def test_post_decision_enqueue_compact_payload_only(monkeypatch):
    from optionedge_ai.orchestration.app_orchestrator import AppOrchestrator
    orch = object.__new__(AppOrchestrator)
    records = []
    class Logs:
        def log(self, name, payload):
            records.append((name, payload))
    class Exec:
        def submit(self, fn):
            fn()
            return SimpleNamespace()
    orch.logs = Logs()
    orch._post_decision_executor = Exec()
    decision = SimpleNamespace(instrument="NIFTY", decision_id="D1", status="NO_TRADE", selected_strategy="bull_call_spread", primary_reject_reason="NO_APPROVED_EXECUTABLE_STRATEGY", rejection_stage="STRATEGY_SELECTION", rejection_severity="WARNING", final_score=12.0)
    started = time.perf_counter()
    AppOrchestrator._enqueue_no_execution_post_decision(orch, decision, {"decision_id": "D1", "trade_id": "NO_TRADE"})
    assert (time.perf_counter() - started) < 0.05
    assert records and records[0][1]["status"] == "NO_EXECUTION_POST_DECISION_COMPACT"
    assert "chart_snapshot" not in records[0][1]


def test_queue_full_drops_extended_payload_not_decision(monkeypatch):
    from optionedge_ai.orchestration.app_orchestrator import AppOrchestrator
    orch = object.__new__(AppOrchestrator)
    class Exec:
        def submit(self, fn):
            raise RuntimeError("full")
    orch._post_decision_executor = Exec()
    decision = SimpleNamespace(instrument="NIFTY", decision_id="D1", status="NO_TRADE", selected_strategy=None, primary_reject_reason="X", rejection_stage="Y", rejection_severity="WARNING", final_score=0.0)
    AppOrchestrator._enqueue_no_execution_post_decision(orch, decision, {"decision_id": "D1", "trade_id": "NO_TRADE"})
