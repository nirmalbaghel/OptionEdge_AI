from __future__ import annotations

import time

from optionedge_ai.runtime.api_repair_scheduler import ApiRepairPriority, ApiRepairRequest, ApiRepairScheduler
from optionedge_ai.runtime.api_repair_worker import ApiRepairWorker


def test_api_repair_submit_repair_maps_kind_to_priority_domain_and_timeout() -> None:
    scheduler = ApiRepairScheduler(capacity=10)

    result = scheduler.submit_repair(
        repair_kind="SELECTED_LEG_QUOTE_DEPTH",
        dedupe_key="NIFTY:selected-leg",
        payload={"symbol": "NIFTY"},
    )
    request = scheduler.next_request()

    assert result.accepted is True
    assert request is not None
    assert request.priority == ApiRepairPriority.P1_SELECTED_LEG_QUOTE_DEPTH
    assert request.domain == "QUOTE_DEPTH"
    assert request.timeout_ms == 300
    assert request.payload["symbol"] == "NIFTY"
    assert scheduler.metrics()["current_decision_waits_for_repair"] is False


def test_api_repair_submit_repair_dedupes_by_key_before_current_decision_waits() -> None:
    scheduler = ApiRepairScheduler(capacity=10)

    first = scheduler.submit_repair(repair_kind="OPTION_CHAIN_COVERAGE", dedupe_key="NIFTY:chain")
    second = scheduler.submit_repair(repair_kind="OPTION_CHAIN_COVERAGE", dedupe_key="NIFTY:chain")

    assert first.accepted is True
    assert second.accepted is False
    assert second.reason == "REPAIR_DEDUPED"
    metrics = scheduler.metrics()
    assert metrics["repair_deduped"] == 1
    assert metrics["current_decision_waits_for_repair"] is False


def test_api_repair_worker_marks_slow_handler_timeout_and_does_not_block_decision_contract() -> None:
    scheduler = ApiRepairScheduler(capacity=10)
    scheduler.submit_repair(
        repair_kind="DASHBOARD_REPORT_REFRESH",
        dedupe_key="dash:slow",
        timeout_ms=1,
        max_retries=0,
    )
    worker = ApiRepairWorker(
        scheduler,
        handlers={"DASHBOARD_REPORT_REFRESH": lambda request: (time.sleep(0.01) or {"ok": True})},
    )

    result = worker.process_next()

    assert result is not None
    assert result.status == "TIMEOUT"
    assert result.current_decision_waits_for_repair is False
    assert result.trade_hot_path is False
    assert scheduler.metrics()["repair_failed"] >= 1


def test_api_repair_circuit_blocks_domain_after_failure_threshold() -> None:
    scheduler = ApiRepairScheduler(capacity=10, circuit_failure_threshold=1, circuit_cooldown_seconds=60)
    request = ApiRepairRequest(
        priority=ApiRepairPriority.P0_BROKER_ORDER_TRUTH,
        domain="BROKER_TRUTH",
        repair_kind="BROKER_TRUTH_SYNC",
        dedupe_key="broker:1",
        max_retries=0,
    )
    scheduler.submit(request)

    scheduler.fail(request, "broker unavailable")
    blocked = scheduler.submit_repair(repair_kind="BROKER_TRUTH_SYNC", dedupe_key="broker:2")

    assert blocked.accepted is False
    assert blocked.reason == "REPAIR_CIRCUIT_OPEN"
    assert blocked.circuit_state == "OPEN"
    assert scheduler.metrics()["repair_circuit_states"]["BROKER_TRUTH"]["state"] == "OPEN"


def test_api_repair_priority_queue_drops_low_priority_when_higher_priority_arrives() -> None:
    scheduler = ApiRepairScheduler(capacity=1)
    low = scheduler.submit_repair(repair_kind="DASHBOARD_REPORT_REFRESH", dedupe_key="dash:1")
    high = scheduler.submit_repair(repair_kind="BROKER_TRUTH_SYNC", dedupe_key="broker:1")

    assert low.accepted is True
    assert high.accepted is True
    request = scheduler.next_request()
    assert request is not None
    assert request.priority == ApiRepairPriority.P0_BROKER_ORDER_TRUTH
    assert scheduler.metrics()["repair_dropped_low_priority"] == 1
