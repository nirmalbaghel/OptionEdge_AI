from __future__ import annotations

import inspect
import time

from optionedge_ai.runtime import ApiRepairPriority, ApiRepairRequest, ApiRepairScheduler, ApiRepairWorker
from optionedge_ai.orchestration.decision_pipeline import DecisionPipeline
from optionedge_ai.state_store.decision_snapshot import SnapshotReadService


def test_phase6_repair_request_schema_and_no_current_decision_wait_contract() -> None:
    scheduler = ApiRepairScheduler(capacity=10)
    result = scheduler.submit_repair(
        repair_kind="SELECTED_LEG_QUOTE_DEPTH_REPAIR",
        dedupe_key="NIFTY:selected:quote",
        payload={"symbol": "NIFTY", "snapshot_id": "snap-1"},
        requested_by_component="QuoteStateStore",
        causation_id="cause-1",
        correlation_id="corr-1",
        current_decision_wait_allowed=False,
        tradingsymbol="NIFTY24JUN23000CE",
    )
    request = scheduler.next_request()
    assert result.accepted is True
    assert result.repair_queued is True
    assert result.current_decision_waited_for_repair is False
    assert request is not None
    assert request.request_id.startswith("REP-")
    assert request.dedupe_key == "NIFTY:selected:quote"
    assert request.priority == ApiRepairPriority.P1_SELECTED_LEG_QUOTE_DEPTH
    assert request.circuit_domain == "selected_leg_quote_depth"
    assert request.created_from_snapshot_id == "snap-1"
    assert request.requested_by_component == "QuoteStateStore"
    assert request.current_decision_wait_allowed is False
    assert request.fingerprint


def test_phase6_rejects_current_decision_wait_allowed_repair() -> None:
    scheduler = ApiRepairScheduler(capacity=10)
    result = scheduler.submit_repair(
        repair_kind="SELECTED_LEG_QUOTE_DEPTH_REPAIR",
        dedupe_key="NIFTY:bad-wait",
        current_decision_wait_allowed=True,
    )
    assert result.accepted is False
    assert result.reason == "CURRENT_DECISION_REPAIR_WAIT_FORBIDDEN"
    assert scheduler.metrics()["current_decision_waited_for_repair"] is False
    assert scheduler.metrics()["scan_time_repair_wait_ms"] == 0.0


def test_phase6_dedupe_priority_and_no_retry_storm() -> None:
    scheduler = ApiRepairScheduler(capacity=5)
    first = scheduler.submit_repair(repair_kind="OPTION_CHAIN_COVERAGE_REPAIR", dedupe_key="NIFTY:chain")
    dup = scheduler.submit_repair(repair_kind="OPTION_CHAIN_COVERAGE_REPAIR", dedupe_key="NIFTY:chain")
    broker = scheduler.submit_repair(repair_kind="BROKER_ORDER_POSITION_SYNC", dedupe_key="NIFTY:broker")
    assert first.accepted is True
    assert dup.accepted is False
    assert dup.reason == "REPAIR_DEDUPED"
    assert broker.accepted is True
    assert scheduler.metrics()["repair_dedupe_count"] == 1
    assert scheduler.next_request().priority == ApiRepairPriority.P0_BROKER_ORDER_TRUTH


def test_phase6_circuit_breaker_open_half_open_closed_flow() -> None:
    scheduler = ApiRepairScheduler(capacity=10, circuit_failure_threshold=1, circuit_cooldown_seconds=0.01)
    req = ApiRepairRequest(ApiRepairPriority.P1_SELECTED_LEG_QUOTE_DEPTH, "QUOTE_DEPTH", "SELECTED_LEG_QUOTE_DEPTH_REPAIR", "NIFTY:q", retry_budget=0)
    assert scheduler.submit(req).accepted
    scheduler.fail(req, "upstream unavailable")
    blocked = scheduler.submit_repair(repair_kind="SELECTED_LEG_QUOTE_DEPTH_REPAIR", dedupe_key="NIFTY:q2")
    assert blocked.accepted is False
    assert blocked.reason == "REPAIR_CIRCUIT_OPEN"
    assert scheduler.metrics()["repair_circuit_state_by_domain"]["selected_leg_quote_depth"]["state"] == "OPEN"
    time.sleep(0.12)
    allowed = scheduler.submit_repair(repair_kind="SELECTED_LEG_QUOTE_DEPTH_REPAIR", dedupe_key="NIFTY:q3")
    assert allowed.accepted is True
    req2 = scheduler.next_request()
    assert req2 is not None
    assert scheduler.metrics()["repair_circuit_state_by_domain"]["selected_leg_quote_depth"]["state"] in {"HALF_OPEN", "CLOSED"}
    scheduler.complete(req2, latency_ms=1.0, state_store_write_count=1)
    assert scheduler.metrics()["repair_circuit_state_by_domain"]["selected_leg_quote_depth"]["state"] == "CLOSED"
    assert scheduler.metrics()["repair_output_state_store_write_count"] == 1


def test_phase6_micro_batching_batches_compatible_non_p0_repairs_only() -> None:
    scheduler = ApiRepairScheduler(capacity=10)
    scheduler.submit_repair(repair_kind="SELECTED_LEG_QUOTE_DEPTH_REPAIR", dedupe_key="NIFTY:q1")
    scheduler.submit_repair(repair_kind="SELECTED_LEG_QUOTE_DEPTH_REPAIR", dedupe_key="NIFTY:q2")
    scheduler.submit_repair(repair_kind="OPTION_CHAIN_COVERAGE_REPAIR", dedupe_key="NIFTY:c1")
    batch = scheduler.next_batch(max_batch_size=5)
    assert len(batch) == 2
    assert {x.dedupe_key for x in batch} == {"NIFTY:q1", "NIFTY:q2"}
    assert scheduler.metrics()["micro_batch_flush_count"] >= 1


def test_phase6_rate_limit_and_retry_budget_exhaustion_are_explicit() -> None:
    scheduler = ApiRepairScheduler(capacity=10, per_domain_rate_limit=1, rate_limit_window_seconds=60, circuit_failure_threshold=99)
    assert scheduler.submit_repair(repair_kind="DASHBOARD_REPORT_REFRESH", dedupe_key="dash:1").accepted
    assert scheduler.submit_repair(repair_kind="DASHBOARD_REPORT_REFRESH", dedupe_key="dash:2").accepted
    worker = ApiRepairWorker(scheduler, handlers={"DASHBOARD_REPORT_REFRESH": lambda req: {"ok": True}})
    first = worker.process_next()
    second = worker.process_next()
    assert first is not None and first.status == "SUCCESS"
    assert second is not None and second.status == "DEFERRED"
    assert second.reason == "REPAIR_RATE_LIMITED"
    assert scheduler.metrics()["rate_limit_block_count"] == 1
    assert scheduler.metrics()["repair_execution_rate_limit_deferred_count"] == 1

    scheduler2 = ApiRepairScheduler(capacity=10, circuit_failure_threshold=99)
    req = ApiRepairRequest(ApiRepairPriority.P4_DASHBOARD_REPORT_REFRESH, "DASHBOARD_REPORT", "DASHBOARD_REPORT_REFRESH", "dash:fail", retry_budget=0)
    scheduler2.submit(req)
    result = scheduler2.fail(req, "boom")
    assert result.reason == "REPAIR_RETRY_BUDGET_EXHAUSTED"
    assert scheduler2.metrics()["retry_budget_exhausted_count"] == 1


def test_phase6_worker_executes_micro_batches_outside_hot_path_and_records_state_writes() -> None:
    scheduler = ApiRepairScheduler(capacity=10)
    scheduler.submit_repair(repair_kind="OPTION_CHAIN_COVERAGE_REPAIR", dedupe_key="NIFTY:c1")
    scheduler.submit_repair(repair_kind="OPTION_CHAIN_COVERAGE_REPAIR", dedupe_key="NIFTY:c2")
    worker = ApiRepairWorker(
        scheduler,
        handlers={"OPTION_CHAIN_COVERAGE_REPAIR": lambda req: {"state_store_write_count": 1, "ok": True}},
        state_writers={"OPTION_CHAIN": lambda req, payload: 1},
    )
    batches = worker.drain_batches(max_batches=1, max_batch_size=5)
    assert len(batches) == 1
    assert len(batches[0]) == 2
    assert all(r.status == "SUCCESS" for r in batches[0])
    metrics = scheduler.metrics()
    assert metrics["repair_output_state_store_write_count"] == 2
    assert metrics["current_decision_waited_for_repair"] is False


def test_phase6_dashboard_health_snapshot_is_support_friendly() -> None:
    scheduler = ApiRepairScheduler(capacity=10)
    scheduler.submit_repair(repair_kind="BROKER_ORDER_POSITION_SYNC", dedupe_key="broker:1")
    health = scheduler.health_snapshot()
    assert "queue_depth_by_priority" in health
    assert "circuit_state_by_domain" in health
    assert "p0_p1_health_summary" in health
    assert health["current_decision_waited_for_repair"] is False


def test_phase6_snapshot_and_decision_pipeline_do_not_wait_for_repair_by_source() -> None:
    dp_src = inspect.getsource(DecisionPipeline.run_once)
    sr_src = inspect.getsource(SnapshotReadService.read)
    forbidden = ["process_next(", "drain(", "drain_batches(", "time.sleep(", "wait_for_repair", "repair_worker"]
    for token in forbidden:
        assert token not in dp_src
        assert token not in sr_src


def test_phase6_zero_overclaim_fix6_rejects_ambiguous_unknown_repair_kind() -> None:
    scheduler = ApiRepairScheduler(capacity=10)
    result = scheduler.submit_repair(repair_kind="UNKNOWN_RUNTIME_FIX", dedupe_key="x:1")
    assert result.accepted is False
    assert result.reason.startswith("REPAIR_INVALID_REQUEST:UNREGISTERED_REPAIR_KIND")
    assert result.current_decision_waited_for_repair is False


def test_phase6_zero_overclaim_fix6_supersession_latest_wins_and_batch_metrics() -> None:
    scheduler = ApiRepairScheduler(capacity=10, default_batch_window_ms=11.0)
    first = scheduler.submit_repair(
        repair_kind="DASHBOARD_REPORT_REFRESH",
        dedupe_key="dash:old",
        supersedes_key="dashboard:NIFTY",
    )
    second = scheduler.submit_repair(
        repair_kind="DASHBOARD_REPORT_REFRESH",
        dedupe_key="dash:new",
        supersedes_key="dashboard:NIFTY",
    )
    assert first.accepted is True
    assert second.accepted is True
    batch = scheduler.next_batch(max_batch_size=5)
    assert [r.dedupe_key for r in batch] == ["dash:new"]
    metrics = scheduler.metrics()
    assert metrics["repair_batch_size"] == 1
    assert metrics["repair_queue_size"] == 0


def test_phase6_zero_overclaim_fix6_redacts_sensitive_payload_in_request_dict() -> None:
    req = ApiRepairRequest(
        ApiRepairPriority.P1_SELECTED_LEG_QUOTE_DEPTH,
        "QUOTE_DEPTH",
        "SELECTED_LEG_QUOTE_DEPTH_REPAIR",
        "NIFTY:redact",
        payload={"api_key": "abc", "access_token": "secret-token", "symbol": "NIFTY"},
    )
    payload = req.to_dict()["payload"]
    assert payload["api_key"] == "<REDACTED>"
    assert payload["access_token"] == "<REDACTED>"
    assert payload["symbol"] == "NIFTY"


def test_phase6_zero_overclaim_fix6_worker_requires_approved_state_writer_for_declared_state_output() -> None:
    scheduler = ApiRepairScheduler(capacity=10)
    scheduler.submit_repair(repair_kind="OPTION_CHAIN_COVERAGE_REPAIR", dedupe_key="NIFTY:writer")
    worker = ApiRepairWorker(
        scheduler,
        handlers={"OPTION_CHAIN_COVERAGE_REPAIR": lambda req: {"requires_state_store_write": True, "state_store_payload": {"rows": 1}}},
    )
    result = worker.process_next()
    assert result is not None
    assert result.status == "REJECTED"
    assert result.reason.startswith("REPAIR_OUTPUT_REJECTED")
    assert scheduler.metrics()["repair_output_rejected_count"] == 1

    scheduler2 = ApiRepairScheduler(capacity=10)
    scheduler2.submit_repair(repair_kind="OPTION_CHAIN_COVERAGE_REPAIR", dedupe_key="NIFTY:writer2")
    worker2 = ApiRepairWorker(
        scheduler2,
        handlers={"OPTION_CHAIN_COVERAGE_REPAIR": lambda req: {"requires_state_store_write": True, "state_store_payload": {"rows": 1}}},
        state_writers={"OPTION_CHAIN": lambda req, payload: 1},
    )
    result2 = worker2.process_next()
    assert result2 is not None
    assert result2.status == "SUCCESS"
    assert scheduler2.metrics()["repair_output_state_store_write_count"] == 1


def test_phase6_zero_overclaim_fix6_circuit_open_count_is_current_not_cumulative() -> None:
    scheduler = ApiRepairScheduler(capacity=10, circuit_failure_threshold=1, circuit_cooldown_seconds=0.01)
    req = ApiRepairRequest(ApiRepairPriority.P1_SELECTED_LEG_QUOTE_DEPTH, "QUOTE_DEPTH", "SELECTED_LEG_QUOTE_DEPTH_REPAIR", "NIFTY:circuit", retry_budget=0)
    assert scheduler.submit(req).accepted
    scheduler.fail(req, "boom")
    assert scheduler.metrics()["repair_circuit_open_count"] == 1
    time.sleep(0.12)
    allowed = scheduler.submit_repair(repair_kind="SELECTED_LEG_QUOTE_DEPTH_REPAIR", dedupe_key="NIFTY:probe")
    assert allowed.accepted is True
    probe = scheduler.next_request()
    assert probe is not None
    scheduler.complete(probe, latency_ms=1.0)
    assert scheduler.metrics()["repair_circuit_open_count"] == 0


def test_phase6_reaudit_fix2_duplicates_do_not_consume_execution_rate_limit() -> None:
    scheduler = ApiRepairScheduler(capacity=10, per_domain_rate_limit=1, rate_limit_window_seconds=60)
    assert scheduler.submit_repair(repair_kind="SELECTED_LEG_QUOTE_DEPTH_REPAIR", dedupe_key="NIFTY:dup").accepted
    duplicate = scheduler.submit_repair(repair_kind="SELECTED_LEG_QUOTE_DEPTH_REPAIR", dedupe_key="NIFTY:dup")
    assert duplicate.accepted is False
    assert duplicate.reason == "REPAIR_DEDUPED"
    assert scheduler.metrics()["rate_limit_block_count"] == 0


def test_phase6_reaudit_fix2_worker_does_not_call_handler_when_execution_rate_limited() -> None:
    scheduler = ApiRepairScheduler(capacity=10, per_domain_rate_limit=1, rate_limit_window_seconds=60)
    scheduler.submit_repair(repair_kind="DASHBOARD_REPORT_REFRESH", dedupe_key="dash:first")
    scheduler.submit_repair(repair_kind="DASHBOARD_REPORT_REFRESH", dedupe_key="dash:second")
    calls = {"count": 0}

    def handler(req):
        calls["count"] += 1
        return {"ok": True}

    worker = ApiRepairWorker(scheduler, handlers={"DASHBOARD_REPORT_REFRESH": handler})
    first = worker.process_next()
    second = worker.process_next()
    assert first is not None and first.status == "SUCCESS"
    assert second is not None and second.status == "DEFERRED"
    assert calls["count"] == 1
    assert scheduler.metrics()["repair_queue_size"] == 1


def test_phase6_reaudit_fix2_handler_result_string_redaction() -> None:
    scheduler = ApiRepairScheduler(capacity=10)
    scheduler.submit_repair(repair_kind="DASHBOARD_REPORT_REFRESH", dedupe_key="dash:redact")
    worker = ApiRepairWorker(
        scheduler,
        handlers={"DASHBOARD_REPORT_REFRESH": lambda req: {"message": "access_token=secret-token should not appear"}},
    )
    result = worker.process_next()
    assert result is not None
    assert result.handler_result["message"] == "<REDACTED>"


def test_phase6_reaudit_fix2_state_store_write_count_requires_approved_writer() -> None:
    scheduler = ApiRepairScheduler(capacity=10)
    scheduler.submit_repair(repair_kind="SELECTED_LEG_QUOTE_DEPTH_REPAIR", dedupe_key="NIFTY:quote-write")
    worker = ApiRepairWorker(
        scheduler,
        handlers={"SELECTED_LEG_QUOTE_DEPTH_REPAIR": lambda req: {"state_store_write_count": 1, "quote": {"bid": 1}}},
    )
    result = worker.process_next()
    assert result is not None
    assert result.status == "REJECTED"
    assert result.reason.startswith("REPAIR_OUTPUT_REJECTED")


def test_phase6_confidence_audit_rejects_missing_dedupe_key_instead_of_autogenerating_runtime_repair() -> None:
    scheduler = ApiRepairScheduler(capacity=10)
    result = scheduler.submit(ApiRepairRequest(
        ApiRepairPriority.P1_SELECTED_LEG_QUOTE_DEPTH,
        "QUOTE_DEPTH",
        "SELECTED_LEG_QUOTE_DEPTH_REPAIR",
        "",
    ))
    assert result.accepted is False
    assert result.reason == "REPAIR_INVALID_REQUEST:DEDUPE_KEY_REQUIRED"
    assert scheduler.metrics()["repair_queue_size"] == 0


def test_phase6_confidence_audit_app_orchestrator_runtime_repair_uses_micro_batch_drain() -> None:
    from optionedge_ai.orchestration.app_orchestrator import AppOrchestrator

    src = inspect.getsource(AppOrchestrator._process_api_repairs_after_cycle)
    assert "drain_batches(" in src
    assert "batch_count" in src
    assert "batch_sizes" in src
    assert "current_decision_waits_for_repair" in src
    assert "trade_hot_path" in src


def test_phase6_confidence_audit_orchestrator_registers_approved_state_writer_paths() -> None:
    from optionedge_ai.orchestration.app_orchestrator import AppOrchestrator

    src = inspect.getsource(AppOrchestrator._build_api_repair_worker)
    assert "register_state_writer" in src
    assert "QUOTE_DEPTH" in src
    assert "OPTION_CHAIN" in src
    assert "MTF_BACKFILL" in src
    assert "BROKER_TRUTH" in src


def test_phase6_confidence_audit_worker_accepts_market_state_repair_only_with_registered_writer() -> None:
    scheduler = ApiRepairScheduler(capacity=10)
    scheduler.submit_repair(repair_kind="SELECTED_LEG_QUOTE_DEPTH_REPAIR", dedupe_key="NIFTY:approved-writer")
    worker = ApiRepairWorker(
        scheduler,
        handlers={"SELECTED_LEG_QUOTE_DEPTH_REPAIR": lambda req: {
            "requires_state_store_write": True,
            "approved_state_writer_path": "DecisionPipeline.prepare_warm_state",
            "state_store_write_count": 1,
        }},
        state_writers={"QUOTE_DEPTH": lambda req, payload: int(payload.get("state_store_write_count", 0) or 0)},
    )
    result = worker.process_next()
    assert result is not None
    assert result.status == "SUCCESS"
    assert scheduler.metrics()["repair_output_state_store_write_count"] == 1
