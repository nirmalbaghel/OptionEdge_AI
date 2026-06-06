from __future__ import annotations

from optionedge_ai.state_store import PreparedStateAssembler, SnapshotReadService, VersionedDecisionStateStore
from optionedge_ai.observability.professional_latency_report import ProfessionalLatencyReportBuilder


def _ready_fragments() -> list[dict[str, object]]:
    return [
        {
            "state_versions": {"quote": "q1"},
            "freshness_ages_ms": {"quote_age_ms": 20.0, "selected_leg_age_ms": 20.0},
            "selected_leg_executable_status": {"status": "EXECUTABLE", "legs": [{"status": "EXECUTABLE"}]},
            "data_source_summary": {"quote": "WEBSOCKET"},
        },
        {
            "state_versions": {"option_chain": "oc1"},
            "freshness_ages_ms": {"option_chain_age_ms": 30.0},
            "_prepared_option_chain_snapshot": {"snapshot_id": "oc1"},
        },
        {
            "state_versions": {"candles": "c1"},
            "freshness_ages_ms": {"candle_5m_age_ms": 40.0},
            "mtf_readiness": {"status": "READY"},
        },
        {
            "state_versions": {"features": "f1"},
            "policy_config_model_versions": {"feature_state": "f1"},
        },
        {
            "state_versions": {"risk": "r1"},
            "risk_readiness": {"status": "READY"},
        },
        {
            "state_versions": {"position": "p1"},
            "position_readiness": {"status": "READY"},
        },
        {
            "state_versions": {"broker_truth": "b1"},
            "broker_truth_readiness": {"status": "READY"},
            "idempotency_readiness": {"status": "READY"},
        },
    ]


def test_snapshot_read_envelope_carries_mandatory_zero_runtime_proof_metrics() -> None:
    state = PreparedStateAssembler().assemble(
        symbol="NIFTY",
        decision_id="D1",
        fragments=_ready_fragments(),
    ).prepared_state

    envelope = SnapshotReadService({"NIFTY": state}, snapshot_ttl_ms=500).read(symbol="NIFTY", decision_id="D1")

    assert envelope.trade_eligible is True
    assert envelope.runtime_proof_metrics["scan_time_kite_quote_calls"] == 0
    assert envelope.runtime_proof_metrics["scan_time_historical_calls"] == 0
    assert envelope.runtime_proof_metrics["decision_hot_path_file_writes"] == 0
    assert envelope.runtime_proof_metrics["decision_hot_path_dashboard_writes"] == 0
    assert envelope.hot_path_purity["forbidden_work_detected"] is False


def test_snapshot_read_hard_blocks_forbidden_hot_path_runtime_metrics() -> None:
    state = PreparedStateAssembler().assemble(
        symbol="NIFTY",
        decision_id="D2",
        fragments=_ready_fragments(),
        runtime_proof_metrics={"decision_hot_path_dashboard_writes": 1},
    ).prepared_state

    envelope = SnapshotReadService({"NIFTY": state}, snapshot_ttl_ms=500).read(symbol="NIFTY", decision_id="D2")

    assert envelope.trade_eligible is False
    assert "hot_path_purity" in envelope.hard_block_layers
    assert "HOT_PATH_DASHBOARD_WRITE" in envelope.reason_codes
    assert "HOT_PATH_FORBIDDEN_WORK_DETECTED" in envelope.reason_codes
    assert envelope.hot_path_purity["forbidden_work_detected"] is True


def test_prepared_state_assembler_publishes_snapshot_read_service_ready_state_to_versioned_store() -> None:
    assembled = PreparedStateAssembler().assemble(
        symbol="NIFTY",
        decision_id="D3",
        fragments=_ready_fragments(),
    )
    store = VersionedDecisionStateStore(default_ttl_ms=15000)
    store.publish_prepared_state(
        symbol="NIFTY",
        prepared_state=assembled.prepared_state,
        source="UNIT_WARM_STATE",
        producer_stage="WARM_STATE_PREPARATION",
    )

    envelope = SnapshotReadService(store, snapshot_ttl_ms=500).read(symbol="NIFTY", decision_id="D3")

    assert envelope.trade_eligible is True
    assert envelope.data_source_summary["hot_path_read_contract"] == "SNAPSHOT_READ_FROM_VERSIONED_STATE"
    assert envelope.snapshot_consistency_status == "PASS"
    assert envelope.runtime_proof_metrics["scan_time_kite_quote_calls"] == 0
    assert store.metrics()["versioned_state_read_hit_count"] >= 1


def test_snapshot_read_deadline_fail_fast_never_becomes_executable() -> None:
    class ExpiredDeadline:
        def check(self, stage: str) -> None:
            raise RuntimeError(f"deadline expired at {stage}")

    envelope = SnapshotReadService({"NIFTY": PreparedStateAssembler().assemble(
        symbol="NIFTY",
        decision_id="D4",
        fragments=_ready_fragments(),
    ).prepared_state}).read(symbol="NIFTY", decision_id="D4", deadline_context=ExpiredDeadline())

    assert envelope.readiness_state == "DIAGNOSTIC_ONLY_LATE"
    assert envelope.diagnostic_only_late is True
    assert envelope.trade_eligible is False
    assert envelope.trade_eligible_data_truth is False
    assert envelope.analysis_available is True


def test_professional_latency_report_publishes_runtime_proof_metrics_from_snapshot_envelope() -> None:
    envelope = SnapshotReadService({"NIFTY": PreparedStateAssembler().assemble(
        symbol="NIFTY",
        decision_id="D5",
        fragments=_ready_fragments(),
    ).prepared_state}).read(symbol="NIFTY", decision_id="D5")

    report = ProfessionalLatencyReportBuilder().build([{"decision_snapshot_envelope": envelope.to_dict()}])
    metrics = {row["metric"]: row for row in report["metrics"]}

    assert metrics["scan_time_kite_quote_calls"]["status"] == "PUBLISHED"
    assert metrics["scan_time_kite_quote_calls"]["latest"] == 0
    assert metrics["scan_time_historical_calls"]["status"] == "PUBLISHED"
    assert metrics["decision_hot_path_file_writes"]["status"] == "PUBLISHED"
    assert metrics["decision_hot_path_dashboard_writes"]["status"] == "PUBLISHED"
