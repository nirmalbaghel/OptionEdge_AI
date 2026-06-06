from __future__ import annotations

from pathlib import Path
import time

import pytest

from optionedge_ai.execution.order_lifecycle_state_machine import (
    OrderIntentLifecycleState,
    OrderLifecycleParityGuard,
    OrderLifecycleStateMachine,
    OrderLifecycleTransitionError,
)
from optionedge_ai.observability import ProfessionalLatencyReportBuilder
from optionedge_ai.orchestration.post_decision_event_bus import AsyncPublisherHub, DecisionLifecycleEvent
from optionedge_ai.runtime import DecisionRequestCoalescer
from optionedge_ai.runtime.executor_bulkhead import BulkheadRejectedError, ExecutorBulkhead
from optionedge_ai.runtime.api_repair_scheduler import ApiRepairPriority, ApiRepairRequest, ApiRepairScheduler
from optionedge_ai.runtime.api_repair_worker import ApiRepairWorker
from optionedge_ai.runtime.warm_state_preparation_worker import WarmStatePreparationWorker
from optionedge_ai.state_store.decision_snapshot import HotPathPurityGuard, HotPathPurityViolation, SnapshotReadService
from optionedge_ai.state_store.live_data_contracts import live_data_adapter_contract_from_option_rows, quote_state_from_mapping
from optionedge_ai.state_store.readiness_promotion import ReadinessPromotionGate
from optionedge_ai.state_store.versioned_decision_state_store import VersionedDecisionStateStore
from optionedge_ai.state_store.versioned_layer_store import VersionedStateLayerStore


def _prepared_state() -> dict:
    return {
        "state_versions": {
            "quote": "q1",
            "option_chain": "oc1",
            "candles": "c1",
            "features": "f1",
            "risk": "r1",
            "position": "p1",
            "broker_truth": "b1",
        },
        "freshness_ages_ms": {"quote": 50, "selected_leg": 45, "option_chain": 80},
        "selected_leg_executable_status": {"status": "EXECUTABLE", "executable": True},
        "spread_slippage_readiness": {"status": "READY"},
        "mtf_readiness": {"status": "DEGRADED"},
        "risk_readiness": {"status": "READY"},
        "broker_truth_readiness": {"status": "READY"},
        "idempotency_readiness": {"status": "READY"},
        "readiness_state": "READY",
        "policy_config_model_versions": {"policy": "p1", "config": "cfg1"},
        "data_source_summary": {"quote": "WEBSOCKET", "repair_wait": False},
    }


def test_snapshot_read_service_returns_immutable_trade_eligible_envelope() -> None:
    service = SnapshotReadService({"NIFTY": _prepared_state()}, snapshot_ttl_ms=500)
    envelope = service.read(symbol="NIFTY", cycle_id="C1", decision_id="D1")
    assert envelope.trade_eligible_data_truth is True
    assert envelope.trade_eligible is True
    assert envelope.idempotency_readiness["status"] == "READY"
    assert envelope.analysis_available is True
    assert envelope.hot_path_purity["guard"] == "SNAPSHOT_READ_ONLY"
    with pytest.raises(TypeError):
        envelope.state_versions["quote"] = "mutated"  # type: ignore[index]


def test_snapshot_read_service_reads_from_versioned_state_store_provider() -> None:
    store = VersionedDecisionStateStore(default_ttl_ms=500)
    store.publish_prepared_state(
        symbol="NIFTY",
        prepared_state=_prepared_state(),
        source="unit_test_prepared_state",
        producer_stage="warm_state_prepare",
    )
    envelope = SnapshotReadService(store, snapshot_ttl_ms=500).read(symbol="NIFTY", cycle_id="C1", decision_id="D1")
    assert envelope.trade_eligible is True
    assert envelope.data_source_summary["hot_path_read_contract"] == "SNAPSHOT_READ_FROM_VERSIONED_STATE"
    assert envelope.snapshot_consistency_status == "PASS"
    assert envelope.layer_consistency_diagnostics["hot_path_read_contract"] == "SNAPSHOT_READ_FROM_VERSIONED_STATE_LAYERS"
    assert store.metrics()["versioned_state_read_hit_count"] >= 1


def test_versioned_layer_store_publishes_professional_layer_manifest() -> None:
    store = VersionedStateLayerStore(default_ttl_ms=500)
    publish_manifest = store.publish_layers_from_prepared_state(
        symbol="NIFTY",
        prepared_state=_prepared_state(),
        source="unit_warm_state",
    )
    assert publish_manifest["published_layer_count"] == 7
    manifest = store.build_snapshot_manifest("NIFTY", expected_versions=_prepared_state()["state_versions"])
    assert manifest["snapshot_consistency_status"] == "PASS"
    assert set(manifest["layers"]) == {"quote", "option_chain", "candles", "features", "risk", "position", "broker_truth"}
    assert manifest["hot_path_read_contract"] == "SNAPSHOT_READ_FROM_VERSIONED_STATE_LAYERS"
    assert store.metrics()["versioned_layer_read_hit_count"] >= 7


def test_snapshot_read_service_blocks_versioned_layer_consistency_mismatch() -> None:
    state = _prepared_state()
    state["versioned_layer_store_manifest"] = {
        "snapshot_consistency_status": "VERSION_MISMATCH",
        "version_mismatch_layers": ["quote"],
        "hot_path_read_contract": "SNAPSHOT_READ_FROM_VERSIONED_STATE_LAYERS",
    }
    state["snapshot_consistency_status"] = "VERSION_MISMATCH"
    envelope = SnapshotReadService({"NIFTY": state}, snapshot_ttl_ms=500).read(symbol="NIFTY", cycle_id="C1", decision_id="D1")
    assert envelope.trade_eligible_data_truth is False
    assert envelope.trade_eligible is False
    assert envelope.analysis_available is True
    assert envelope.snapshot_consistency_status == "VERSION_MISMATCH"
    assert "versioned_state_layer_consistency" in envelope.degraded_layers


class _ExpiredDeadline:
    def check(self, stage_name: str) -> None:
        raise RuntimeError(stage_name)


def test_snapshot_read_service_deadline_fail_fast_never_executable() -> None:
    service = SnapshotReadService({"NIFTY": _prepared_state()})
    envelope = service.read(symbol="NIFTY", cycle_id="C1", decision_id="D1", deadline_context=_ExpiredDeadline())
    assert envelope.readiness_state == "DIAGNOSTIC_ONLY_LATE"
    assert envelope.diagnostic_only_late is True
    assert envelope.trade_eligible is False
    assert envelope.analysis_available is True
    assert "DEADLINE_EXHAUSTED_BEFORE_SNAPSHOT_READ" in envelope.reason_codes


def test_live_data_contract_rejects_ltp_as_executable_bid_or_ask() -> None:
    row = {
        "instrument": "NIFTY",
        "tradingsymbol": "NIFTYTESTCE",
        "ltp": 100.0,
        "bid": 100.0,
        "ask": 101.0,
        "bid_qty": 50,
        "ask_qty": 50,
        "source_type": "WEBSOCKET",
        "timestamp": "2026-06-04T09:20:00",
    }
    quote = quote_state_from_mapping(row, instrument="NIFTY", option=True)
    assert quote.quote_invariants is not None
    assert quote.quote_invariants.ltp_not_used_as_bid is False
    assert quote.executable_safe is False


def test_live_data_adapter_contract_blocks_selected_leg_ltp_as_fake_executable_price() -> None:
    contract = live_data_adapter_contract_from_option_rows(
        symbol="NIFTY",
        expiry="2026-06-04",
        source_type="WEBSOCKET",
        market_row={"spot_price": 23000, "snapshot_id": "S1"},
        option_rows=[
            {
                "selection_role": "SELECTED",
                "strike": 23000,
                "ce_tradingsymbol": "NIFTYCE",
                "ce_ltp": 100.0,
                "ce_bid": 100.0,
                "ce_ask": 101.0,
                "ce_bid_qty": 75,
                "ce_ask_qty": 75,
                "pe_tradingsymbol": "NIFTYPE",
                "pe_ltp": 95.0,
                "pe_bid": 94.0,
                "pe_ask": 95.0,
                "pe_bid_qty": 75,
                "pe_ask_qty": 75,
            }
        ],
    )
    assert contract.readiness_state == "BLOCK"
    assert contract.selected_legs_executable is False
    assert "CE_SELECTED_LEG_NOT_EXECUTABLE_BID_ASK_DEPTH" in contract.data_quality_reason_codes


def test_hot_path_purity_guard_records_forbidden_work() -> None:
    guard = HotPathPurityGuard(raise_on_violation=False)
    guard.check_operation("BROKER_REST_QUOTE_FETCH", stage="decision_hot_path")
    assert guard.diagnostics()[0]["diagnostic"] == "FORBIDDEN_HOT_PATH_OPERATION"
    with pytest.raises(HotPathPurityViolation):
        guard.assert_clean()


@pytest.mark.parametrize(
    "operation",
    [
        "BROKER_REST_QUOTE_FETCH",
        "HISTORICAL_CANDLE_FETCH",
        "MTF_REBUILD",
        "FULL_OPTION_CHAIN_REBUILD",
        "INSTRUMENT_RESOLUTION_FROM_SCRATCH",
        "DASHBOARD_WRITE",
        "REPORT_WRITE",
        "CSV_EXPORT",
        "EXCEL_EXPORT",
        "SVG_OR_CHART_SNAPSHOT_GENERATION",
        "BLOCKING_ALERT_DELIVERY",
    ],
)
def test_hot_path_guard_blocks_forbidden_decision_work(operation: str) -> None:
    guard = HotPathPurityGuard(raise_on_violation=True)
    with pytest.raises(HotPathPurityViolation):
        guard.check_operation(operation, stage="decision_hot_path")


def test_api_repair_scheduler_priority_dedupe_backpressure_and_circuit() -> None:
    scheduler = ApiRepairScheduler(capacity=2, circuit_failure_threshold=1, circuit_cooldown_seconds=60)
    p4 = ApiRepairRequest(ApiRepairPriority.P4_DASHBOARD_REPORT_REFRESH, "dashboard", "refresh", "dash:1")
    p1 = ApiRepairRequest(ApiRepairPriority.P1_SELECTED_LEG_QUOTE_DEPTH, "quotes", "quote_depth", "quote:1")
    p0 = ApiRepairRequest(ApiRepairPriority.P0_BROKER_ORDER_TRUTH, "broker_truth", "sync", "broker:1")
    assert scheduler.submit(p4).accepted is True
    assert scheduler.submit(p1).accepted is True
    assert scheduler.submit(p1).reason == "REPAIR_DEDUPED"
    # Higher priority request can make room by dropping low-priority work.
    assert scheduler.submit(p0).accepted is True
    first = scheduler.next_request()
    assert first is not None
    assert first.priority == ApiRepairPriority.P0_BROKER_ORDER_TRUTH
    result = scheduler.fail(first, "upstream unavailable")
    assert result.circuit_state == "OPEN"
    blocked = scheduler.submit(ApiRepairRequest(ApiRepairPriority.P0_BROKER_ORDER_TRUTH, "broker_truth", "sync", "broker:2"))
    assert blocked.accepted is False
    assert blocked.reason == "REPAIR_CIRCUIT_OPEN"
    assert scheduler.metrics()["current_decision_waits_for_repair"] is False


def test_api_repair_worker_executes_scheduler_owned_repairs_outside_hot_path() -> None:
    scheduler = ApiRepairScheduler(capacity=5)
    calls = []

    def handler(request):
        calls.append(request.repair_kind)
        return {"status": "REPAIRED", "symbol": request.payload.get("symbol"), "trade_hot_path": False}

    worker = ApiRepairWorker(scheduler, handlers={"SELECTED_LEG_QUOTE_DEPTH_REPAIR": handler})
    scheduler.submit(ApiRepairRequest(
        ApiRepairPriority.P1_SELECTED_LEG_QUOTE_DEPTH,
        "QUOTE_DEPTH",
        "SELECTED_LEG_QUOTE_DEPTH_REPAIR",
        "NIFTY:SELECTED",
        payload={"symbol": "NIFTY"},
    ))
    results = worker.drain(max_requests=1, max_elapsed_ms=100)
    assert len(results) == 1
    assert results[0].status == "SUCCESS"
    assert results[0].trade_hot_path is False
    assert results[0].current_decision_waits_for_repair is False
    assert calls == ["SELECTED_LEG_QUOTE_DEPTH_REPAIR"]
    assert scheduler.metrics()["repair_completed"] == 1


def test_idempotency_readiness_blocks_snapshot_trade_eligibility_without_blocking_analysis() -> None:
    state = _prepared_state()
    state["idempotency_readiness"] = {"status": "BLOCK", "reason": "DUPLICATE_INTENT"}
    envelope = SnapshotReadService({"NIFTY": state}).read(symbol="NIFTY", cycle_id="C1", decision_id="D1")
    assert envelope.trade_eligible_data_truth is True
    assert envelope.trade_eligible is False
    assert envelope.analysis_available is True
    assert envelope.idempotency_readiness["reason"] == "DUPLICATE_INTENT"


def test_versioned_state_store_enforces_ttl_and_reports_miss() -> None:
    store = VersionedDecisionStateStore(default_ttl_ms=1000)
    store.publish_prepared_state(symbol="NIFTY", prepared_state=_prepared_state(), source="unit", producer_stage="prepare")
    assert store.read_prepared_state("NIFTY") is not None
    record = store._records["NIFTY"]  # deterministic expiry without timing flake
    object.__setattr__(record, "expires_at_monotonic", 0.0)
    assert store.read_prepared_state("NIFTY") is None
    metrics = store.metrics()
    assert metrics["versioned_state_expired_count"] >= 1
    assert metrics["hot_path_read_contract"] == "SNAPSHOT_READ_FROM_VERSIONED_STATE"


def test_versioned_state_store_retention_survives_handoff_and_accounts_read_age() -> None:
    store = VersionedDecisionStateStore(default_ttl_ms=5000)
    store.publish_prepared_state(symbol="NIFTY", prepared_state=_prepared_state(), source="unit", producer_stage="prepare")
    record = store._records["NIFTY"]
    object.__setattr__(record, "created_monotonic", record.created_monotonic - 2.0)
    object.__setattr__(record, "expires_at_monotonic", time.monotonic() + 3.0)
    state = store.read_prepared_state("NIFTY")
    assert state is not None
    assert state["freshness_ages_ms"]["quote"] >= 2000.0
    assert state["freshness_ages_ms"]["selected_leg"] >= 2000.0
    assert state["freshness_ages_ms"]["versioned_state_age_ms"] >= 2000.0
    assert state["data_source_summary"]["versioned_state_age_ms"] >= 2000.0


def test_snapshot_read_service_hard_blocks_stale_selected_leg_freshness() -> None:
    state = _prepared_state()
    state["freshness_ages_ms"] = {"quote": 7101.0, "selected_leg": 7101.0, "option_chain": 100.0}
    envelope = SnapshotReadService({"NIFTY": state}, snapshot_ttl_ms=500).read(symbol="NIFTY", cycle_id="C1", decision_id="D1")
    assert envelope.trade_eligible_data_truth is False
    assert envelope.trade_eligible is False
    assert envelope.analysis_available is True
    assert envelope.readiness_state == "DATA_NOT_READY_REPAIR_QUEUED"
    assert "selected_leg" in envelope.hard_block_layers
    assert "SELECTED_LEG_FRESHNESS_STALE" in envelope.reason_codes


def test_readiness_promotion_gate_blocks_warming_state_and_allows_trade_ready() -> None:
    gate = ReadinessPromotionGate()
    warming = gate.evaluate({"state_versions": {"quote": "q1"}, "selected_leg_executable_status": {"status": "EXECUTABLE"}})
    assert warming.state == "WARMING"
    assert warming.trade_eligible_data_truth is False
    ready = gate.evaluate(_prepared_state())
    assert ready.state == "TRADE_READY_DEGRADED"
    assert ready.trade_eligible_data_truth is True


def test_versioned_store_attaches_readiness_promotion_and_snapshot_read_honors_warming() -> None:
    store = VersionedDecisionStateStore(default_ttl_ms=500)
    warming_state = {"state_versions": {"quote": "q1"}, "selected_leg_executable_status": {"status": "EXECUTABLE"}}
    store.publish_prepared_state(symbol="NIFTY", prepared_state=warming_state, source="unit", producer_stage="warm")
    state = store.read_prepared_state("NIFTY")
    assert state is not None
    assert state["trade_readiness_promotion"]["state"] == "WARMING"
    envelope = SnapshotReadService(store).read(symbol="NIFTY", cycle_id="C1", decision_id="D1")
    assert envelope.trade_eligible is False
    assert envelope.analysis_available is True
    assert envelope.data_source_summary["trade_readiness_state"] == "WARMING"


def test_versioned_store_readiness_promotion_blocks_live_data_adapter_failure() -> None:
    store = VersionedDecisionStateStore(default_ttl_ms=500)
    state = _prepared_state()
    state["live_data_adapter_readiness"] = {"status": "BLOCK", "reason_codes": ["LIVE_DATA_ADAPTER_SELECTED_LEG_INVARIANT_BLOCK"]}
    store.publish_prepared_state(symbol="NIFTY", prepared_state=state, source="unit", producer_stage="warm")
    envelope = SnapshotReadService(store).read(symbol="NIFTY", cycle_id="C1", decision_id="D1")
    assert envelope.trade_eligible is False
    assert "live_data_adapter" in envelope.hard_block_layers
    assert "LIVE_DATA_ADAPTER_BLOCKED" in envelope.reason_codes


def test_versioned_store_snapshot_gc_does_not_evict_pinned_open_order_snapshot() -> None:
    store = VersionedDecisionStateStore(default_ttl_ms=1000, max_records=2)
    s1 = dict(_prepared_state(), snapshot_id="SNAP-PINNED")
    store.publish_prepared_state(symbol="NIFTY", prepared_state=s1, source="unit", producer_stage="warm")
    store.pin_snapshot("SNAP-PINNED", reason="OPEN_ORDER_LIFECYCLE")
    store.publish_prepared_state(symbol="BANKNIFTY", prepared_state=dict(_prepared_state(), snapshot_id="SNAP-2"), source="unit", producer_stage="warm")
    store.publish_prepared_state(symbol="FINNIFTY", prepared_state=dict(_prepared_state(), snapshot_id="SNAP-3"), source="unit", producer_stage="warm")
    metrics = store.metrics()
    assert "SNAP-PINNED" in metrics["versioned_state_pinned_versions"]
    assert store.read_prepared_state("NIFTY") is not None


class _FakeWarmProvider:
    def __init__(self) -> None:
        self.calls = 0

    def get_snapshot(self, symbol: str, deadline_context=None):
        self.calls += 1
        return {"symbol": symbol, "deadline_context": deadline_context}


class _FlatSettings:
    def __init__(self, values: dict) -> None:
        self.values = dict(values)

    def get(self, key: str, default=None):
        return self.values.get(key, default)


def test_warm_state_preparation_worker_blocks_provider_fetch_without_memory_reader() -> None:
    provider = _FakeWarmProvider()
    store = VersionedDecisionStateStore(default_ttl_ms=500)

    def build_state(*, instrument, decision_id, bundle, mode):
        state = _prepared_state()
        state["snapshot_id"] = "SNAP-" + decision_id
        state["data_source_summary"] = {"source": "unit", "bundle_symbol": bundle["symbol"]}
        return state

    worker = WarmStatePreparationWorker(
        snapshot_provider=provider,
        state_store=store,
        prepared_state_builder=build_state,
        mode_provider=lambda: "PAPER",
    )
    result = worker.prepare_symbol("NIFTY", cycle_id="C1", decision_id="D1")
    assert result.status == "WARM_STATE_PREPARE_FAILED"
    assert "QUOTE_STATE_PREPARED_STATE_READER_NOT_ATTACHED" in result.reason
    assert result.trade_hot_path is False
    assert result.current_decision_waits_for_prepare is False
    assert provider.calls == 0
    assert store.read_prepared_state("NIFTY") is None


def test_log_derived_warm_to_hot_delay_requires_prepared_state_reader() -> None:
    provider = _FakeWarmProvider()
    store = VersionedDecisionStateStore()

    def build_state(*, instrument, decision_id, bundle, mode):
        state = _prepared_state()
        state["snapshot_id"] = "SNAP-" + decision_id
        state["cycle_id"] = "LOG-20260605"
        return state

    worker = WarmStatePreparationWorker(
        snapshot_provider=provider,
        state_store=store,
        prepared_state_builder=build_state,
        settings=_FlatSettings({"snapshot_read.ttl_ms": 1000.0}),
        mode_provider=lambda: "PAPER",
    )
    result = worker.prepare_symbol("NIFTY", cycle_id="LOG-20260605", decision_id="D-LOG")
    assert result.status == "WARM_STATE_PREPARE_FAILED"
    assert "QUOTE_STATE_PREPARED_STATE_READER_NOT_ATTACHED" in result.reason
    assert provider.calls == 0
    assert store.read_prepared_state("NIFTY") is None


def test_decision_pipeline_publishes_snapshot_envelope_and_repair_metrics_to_decision_truth() -> None:
    text = Path("optionedge_ai/orchestration/decision_pipeline.py").read_text(encoding="utf-8")
    run_once_start = text.index("    def run_once(")
    attach_start = text.index("    def _attach_strategy_decision_truth", run_once_start)
    run_once_text = text[run_once_start:attach_start]
    assert "SnapshotReadService.read" in text
    assert "VersionedDecisionStateStore.read_prepared_state" not in run_once_text
    assert "versioned_state_store.read_bundle" not in run_once_text
    assert "current_decision_input_authority" in run_once_text
    assert "LiveSnapshotProvider.get_snapshot" not in run_once_text
    assert "OptionChainAnalyzer.build_snapshot" not in run_once_text
    assert "option_chain_read" in run_once_text
    assert "_make_no_prepared_chain_decision" in run_once_text
    assert "DIAGNOSTIC_ONLY_NO_PREPARED_OPTION_CHAIN_SNAPSHOT" in text
    assert '"_prepared_option_chain_snapshot"' in text
    assert "live_data_adapter_contract_from_option_rows" in text
    assert '"live_data_adapter_contract"' in text
    assert '"LIVE_DATA_ADAPTER_SELECTED_LEG_INVARIANT_BLOCK"' in text
    assert "_make_no_prepared_state_decision" in run_once_text
    assert "DIAGNOSTIC_ONLY_SNAPSHOT_READ_NOT_TRADE_ELIGIBLE" in text
    assert "decision_snapshot_envelope" in text
    assert 'truth_payload["decision_snapshot_envelope"]' in text
    assert "ApiRepairScheduler" in text
    assert 'truth_payload["api_repair_scheduler"]' in text
    assert 'truth_payload["versioned_state_store_metrics"]' in text
    assert '"current_decision_waits_for_repair": False' in text


def test_orchestrator_prepares_warm_state_before_symbol_scan() -> None:
    text = Path("optionedge_ai/orchestration/app_orchestrator.py").read_text(encoding="utf-8")
    assert "def _prepare_warm_states_for_cycle" in text
    assert "self.pipeline.prepare_warm_state" in text
    run_cycle = text[text.index("    def run_cycle("):]
    assert run_cycle.index("_prepare_warm_states_for_cycle") < run_cycle.index("def _scan_one")
    assert '"trade_hot_path": False' in text


def test_orchestrator_processes_api_repairs_after_cycle_outside_hot_path() -> None:
    text = Path("optionedge_ai/orchestration/app_orchestrator.py").read_text(encoding="utf-8")
    assert "self.api_repair_worker = self._build_api_repair_worker()" in text
    assert "def _process_api_repairs_after_cycle" in text
    assert "self._api_repair_executor.submit(self._process_api_repairs_after_cycle, cycle_id)" in text
    run_cycle = text[text.index("    def run_cycle("):text.index("    @staticmethod", text.index("    def run_cycle("))]
    assert "_enqueue_api_repair_processing(cycle_id)" in run_cycle
    assert run_cycle.index("_enqueue_api_repair_processing(cycle_id)") > run_cycle.index("CYCLE_SCAN_COMPLETED")


def test_async_publisher_hub_bulkheads_slow_dashboard_and_reports_lag() -> None:
    calls = []

    def slow_dashboard(payload):
        calls.append(payload.get("event_type"))
        import time

        time.sleep(0.05)

    hub = AsyncPublisherHub(handlers={"dashboard": slow_dashboard}, auto_start=True)
    try:
        started = __import__("time").perf_counter()
        result = hub.publish("dashboard", {"event_type": "DASHBOARD_SLOW_TEST", "decision_id": "D1"}, timeout_ms=0)
        elapsed_ms = (__import__("time").perf_counter() - started) * 1000.0
        assert result.accepted is True
        assert elapsed_ms < 20.0
        metrics = hub.metrics()
        assert "dashboard_queue_lag_ms" in metrics
        assert "audit_queue_lag_ms" in metrics
        assert "alert_queue_lag_ms" in metrics
        assert "replay_queue_lag_ms" in metrics
        assert metrics["async_publisher_hub_schema_version"] == "async_publisher_hub.v1"
    finally:
        hub.stop(drain_timeout_ms=500)


def test_compact_replay_pointer_does_not_serialize_full_snapshot_in_hot_path() -> None:
    from optionedge_ai.orchestration.app_orchestrator import AppOrchestrator

    event = DecisionLifecycleEvent.create(
        decision_id="D1",
        cycle_id="C1",
        symbol="NIFTY",
        event_type="NO_TRADE_DECISION",
        mode="PAPER",
        decision_truth={
            "decision_snapshot_envelope": {
                "snapshot_id": "S1",
                "state_versions": {"quote": "q1"},
                "reason_codes": ["NO_PREPARED_VERSIONED_STATE"],
                "readiness_state": "HARD_BLOCK",
                "trade_eligible": False,
                "analysis_available": True,
                "valid_until_monotonic": 123.45,
            }
        },
    )
    pointer = AppOrchestrator._compact_replay_pointer_from_post_decision_event(AppOrchestrator.__new__(AppOrchestrator), event, event.to_dict())
    assert pointer["snapshot_id"] == "S1"
    assert pointer["state_versions"] == {"quote": "q1"}
    assert pointer["hot_path_full_snapshot_serialized"] is False
    assert pointer["full_replay_materialization"] == "ASYNC_COLD_PATH"
    assert pointer["trade_hot_path"] is False


def test_order_lifecycle_state_machine_enforces_required_sequence() -> None:
    sm = OrderLifecycleStateMachine(decision_id="D1", mode="PAPER")
    sm.transition(OrderIntentLifecycleState.INTENT_JOURNALED, "journal")
    sm.transition(OrderIntentLifecycleState.RISK_APPROVED, "risk")
    sm.transition(OrderIntentLifecycleState.AUTO_APPROVED, "auto")
    sm.transition(OrderIntentLifecycleState.ORDER_PREPARED, "prepared")
    sm.transition(OrderIntentLifecycleState.ORDER_SUBMITTED, "submitted")
    sm.transition(OrderIntentLifecycleState.BROKER_ACCEPTED, "accepted")
    sm.transition(OrderIntentLifecycleState.FILLED, "filled")
    sm.transition(OrderIntentLifecycleState.PROTECTION_REQUIRED, "protection required")
    sm.transition(OrderIntentLifecycleState.PROTECTION_PLACED, "protection placed")
    sm.transition(OrderIntentLifecycleState.POSITION_MONITORING, "monitor")
    sm.transition(OrderIntentLifecycleState.EXIT_SIGNALLED, "exit signal")
    sm.transition(OrderIntentLifecycleState.EXIT_SUBMITTED, "exit submitted")
    sm.transition(OrderIntentLifecycleState.EXITED, "exited")
    sm.transition(OrderIntentLifecycleState.RECONCILED, "reconciled")
    assert sm.state == OrderIntentLifecycleState.RECONCILED
    blocked = OrderLifecycleStateMachine(decision_id="D2", mode="PAPER")
    with pytest.raises(OrderLifecycleTransitionError):
        blocked.transition(OrderIntentLifecycleState.ORDER_SUBMITTED, "shortcut")


def test_order_lifecycle_parity_guard_blocks_expired_or_blocked_intent_before_order_preparation() -> None:
    guard = OrderLifecycleParityGuard()
    expired = guard.evaluate(
        decision_id="D1",
        mode="PAPER",
        readiness={gate: True for gate in guard.REQUIRED_GATES},
        valid_until_monotonic=1.0,
        now_monotonic=2.0,
    )
    assert expired.approved_for_order_preparation is False
    assert "ORDER_INTENT_EXPIRED" in expired.reason_codes
    assert expired.paper_order_allowed is False
    blocked = guard.evaluate(
        decision_id="D2",
        mode="LIVE",
        readiness={**{gate: True for gate in guard.REQUIRED_GATES}, "broker_truth": {"status": "BLOCK"}},
    )
    assert blocked.approved_for_submission is False
    assert "broker_truth" in blocked.blocked_gates
    assert blocked.live_order_allowed is False


def test_execution_router_uses_lifecycle_parity_gate_before_smart_or_broker_execution() -> None:
    text = Path("optionedge_ai/execution/execution_router.py").read_text(encoding="utf-8")
    execute_block = text[text.index("    def execute("):]
    assert "self.lifecycle_parity.evaluate_plan(plan)" in execute_block
    assert execute_block.index("self.lifecycle_parity.evaluate_plan(plan)") < execute_block.index("self.smart.prepare(plan)")
    assert "ORDER_LIFECYCLE_PARITY_GATE_BLOCKED" in execute_block


def test_professional_latency_report_builder_tracks_mandatory_metrics_and_layer_targets() -> None:
    report = ProfessionalLatencyReportBuilder().build(
        [
            {
                "snapshot_read_ms": 10,
                "strategy_ms": 80,
                "risk_gate_ms": 7,
                "total_hot_path_ms": 140,
                "freshness_ages_ms": {"quote": 30, "selected_leg": 35, "option_chain": 90},
                "snapshot_consistency_status": "PASS",
                "missing_layers": [],
                "degraded_layers": ["mtf"],
                "hard_block_layers": [],
            }
        ],
        extra_metrics={
            "dashboard_queue_lag_ms": 0,
            "audit_queue_lag_ms": 0,
            "repair_queue_lag_ms": 0,
            "alert_queue_lag_ms": 0,
            "rest_latency_ms": 0,
            "rest_failure_rate": 0,
            "circuit_state": "CLOSED",
            "retry_dedupe_count": 2,
            "broker_paper_sync_status": "SYNCED",
            "fill_verification": "VERIFIED",
            "protection_verification": "VERIFIED",
            "orphan_position_status": "NONE",
        },
    )
    metrics = {row["metric"]: row for row in report["metrics"]}
    assert metrics["snapshot_read_ms"]["status"] == "PUBLISHED"
    assert metrics["snapshot_read_ms"]["p95"] == 10
    assert metrics["dashboard_queue_lag_ms"]["status"] == "PUBLISHED"
    assert report["trade_hot_path_blocks_on_publishers"] is False
    assert report["current_decision_waits_for_repair"] is False
    assert any(row["layer"] == "async_publisher_hub" for row in report["layer_assessments"])


def test_orchestrator_cycle_perf_static_includes_professional_latency_report_and_bulkhead_metrics() -> None:
    text = Path("optionedge_ai/orchestration/app_orchestrator.py").read_text(encoding="utf-8")
    assert "ProfessionalLatencyReportBuilder" in text
    assert "ExecutorBulkhead" in text
    assert '"professional_latency_report": professional_latency_report' in text
    assert '"publisher_metrics": publisher_metrics' in text
    assert '"repair_queue_metrics": repair_metrics' in text
    assert '"executor_bulkhead_metrics": bulkhead_metrics' in text
    assert "_async_publisher_hub.metrics" in text or "publisher_metrics = getattr" in text


def test_executor_bulkhead_rejects_over_capacity_without_blocking_hot_path() -> None:
    import threading
    import time

    release = threading.Event()
    bulkhead = ExecutorBulkhead(name="unit_bulkhead", max_workers=1, max_inflight=1, thread_name_prefix="unit-bulkhead")
    try:
        first = bulkhead.submit(lambda: release.wait(timeout=1.0), block=False)
        started = time.perf_counter()
        second = bulkhead.submit(lambda: "should_not_run", block=False)
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        assert elapsed_ms < 20.0
        with pytest.raises(BulkheadRejectedError):
            second.result(timeout=0.1)
        metrics = bulkhead.metrics()
        assert metrics["unit_bulkhead_rejected"] == 1
        assert metrics["unit_bulkhead_hot_path_blocks"] is False
        release.set()
        assert first.result(timeout=2.0) is True
    finally:
        release.set()
        bulkhead.shutdown(wait=True, cancel_futures=True)


def test_decision_request_coalescer_supersedes_only_active_same_symbol_requests() -> None:
    coalescer = DecisionRequestCoalescer()
    first = coalescer.claim("NIFTY", cycle_id="C1")
    assert coalescer.status(first).current is True
    second = coalescer.claim("NIFTY", cycle_id="C1")
    first_status = coalescer.status(first)
    assert first_status.current is False
    assert first_status.diagnostic_only is True
    assert first_status.trade_eligible is False
    assert coalescer.status(second).current is True
    coalescer.complete(second, decision_id="D2", status="NO_TRADE")
    third = coalescer.claim("NIFTY", cycle_id="C2")
    assert third.supersedes_request_id == ""
    assert coalescer.metrics()["decision_request_coalescing_enabled"] is True


def test_decision_pipeline_integrates_request_coalescing_and_superseded_diagnostic() -> None:
    text = Path("optionedge_ai/orchestration/decision_pipeline.py").read_text(encoding="utf-8")
    assert "DecisionRequestCoalescer" in text
    assert "self.decision_request_coalescer.claim" in text
    assert "self.decision_request_coalescer.status(request_token)" in text
    assert "_make_superseded_decision" in text
    assert "SUPERSEDED_DECISION_REQUEST_DIAGNOSTIC_ONLY" in text
    assert "decision_request_coalescer_metrics" in text
