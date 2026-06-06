from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
import statistics

from optionedge_ai.data.instrument_universe import InstrumentContract, InstrumentUniverseSnapshot, InstrumentUniverseStore
from optionedge_ai.state_store import (
    BrokerTruthStore,
    CandleStateBuilder,
    DedicatedStateStoreSnapshotProvider,
    FeatureStateStore,
    IdempotencyStateStore,
    MarketDataSourceType,
    MTFStateStore,
    OptionChainStateStore,
    PositionStateStore,
    QuoteStateStore,
    RiskStateStore,
    SnapshotReadService,
    DecisionSnapshotEnvelope,
)


def _tick(token: int, symbol: str, bid: float, ask: float, qty: int = 75, ts: datetime | None = None):
    return {
        "instrument_token": token,
        "tradingsymbol": symbol,
        "last_price": (bid + ask) / 2.0,
        "exchange_timestamp": (ts or datetime.now()).isoformat(),
        "depth": {"buy": [{"price": bid, "quantity": qty}], "sell": [{"price": ask, "quantity": qty}]},
    }


def _universe_store() -> InstrumentUniverseStore:
    store = InstrumentUniverseStore()
    store.publish(
        InstrumentUniverseSnapshot(
            symbol="NIFTY",
            readiness_state="UNIVERSE_READY",
            reason_codes=("UNIVERSE_READY",),
            snapshot_version="NIFTY:UNIVERSE:PHASE5",
            created_at=datetime.now().isoformat(),
            selected_expiry="2026-06-25",
            nearest_expiry="2026-06-25",
            selected_atm=25000.0,
            strike_range=(25000.0,),
            strike_spacing=50.0,
            contracts=(
                InstrumentContract(900, "NSE", "NIFTY", "NIFTY", "", 0.0, "", 1, 0.05, 0, required=True),
                InstrumentContract(101, "NFO", "NIFTY26JUN25000CE", "NIFTY", "2026-06-25", 25000.0, "CE", 75, 0.05, 0, selected_leg=True, required=True),
                InstrumentContract(102, "NFO", "NIFTY26JUN25000PE", "NIFTY", "2026-06-25", 25000.0, "PE", 75, 0.05, 0, selected_leg=True, required=True),
            ),
            subscription_health_status="READY",
        )
    )
    return store


def _state_stack(*, include_mtf: bool = True):
    universe = _universe_store()
    quote = QuoteStateStore(freshness_limit_ms=10_000_000.0)
    option_chain = OptionChainStateStore(freshness_limit_ms=10_000_000.0)
    option_chain.bind_to_quote_store(quote)
    snapshot = universe.read("NIFTY")
    assert snapshot is not None
    option_chain.register_universe(
        snapshot,
        selected_tradingsymbols=["NIFTY26JUN25000CE", "NIFTY26JUN25000PE"],
        quote_store=quote,
        bootstrap_existing_quotes=False,
    )
    candle = CandleStateBuilder(builder_lag_limit_ms=10_000_000.0)
    mtf = MTFStateStore(freshness_limit_ms=10_000_000.0)
    feature = FeatureStateStore()
    quote.subscribe(lambda q: feature.publish_from_mtf(mtf.publish_from_candles(symbol="NIFTY", candle_builder=candle)) if candle.on_quote_state_update(q) and include_mtf else None)
    base = datetime.now() - timedelta(minutes=40)
    for idx in range(35):
        quote.publish_quote(_tick(900, "NIFTY", 24999 + idx, 25001 + idx, ts=base + timedelta(minutes=idx)), source_type=MarketDataSourceType.WEBSOCKET)
    quote.publish_quote(_tick(101, "NIFTY26JUN25000CE", 100, 101), option=True, source_type=MarketDataSourceType.WEBSOCKET)
    quote.publish_quote(_tick(102, "NIFTY26JUN25000PE", 98, 99), option=True, source_type=MarketDataSourceType.WEBSOCKET)
    risk = RiskStateStore(); risk.publish(symbol="NIFTY", status="READY", version="risk:v1")
    pos = PositionStateStore(); pos.publish(symbol="NIFTY", status="READY", version="position:v1")
    broker = BrokerTruthStore(); broker.publish(symbol="NIFTY", status="READY", version="broker:v1")
    idem = IdempotencyStateStore(); idem.publish(symbol="NIFTY", status="READY", version="idem:v1")
    return universe, quote, option_chain, mtf, feature, pos, risk, broker, idem


def _service(*, include_mtf: bool = True) -> SnapshotReadService:
    universe, quote, option_chain, mtf, feature, pos, risk, broker, idem = _state_stack(include_mtf=include_mtf)
    provider = DedicatedStateStoreSnapshotProvider(
        instrument_universe_store=universe,
        quote_state_store=quote,
        option_chain_state_store=option_chain,
        mtf_state_store=mtf,
        feature_state_store=feature,
        position_state_store=pos,
        risk_state_store=risk,
        broker_truth_store=broker,
        idempotency_state_store=idem,
    )
    return SnapshotReadService(provider, snapshot_ttl_ms=1000, max_snapshot_read_ms=250)


def test_phase5_snapshot_read_service_reads_dedicated_stores_as_final_input_source() -> None:
    envelope = _service().read(symbol="NIFTY", cycle_id="C5", decision_id="D5")
    assert envelope.data_source_summary["snapshot_read_truth_source"] == "DedicatedStateStoreSnapshotProvider"
    assert envelope.data_source_summary["decision_input_source"] == "SnapshotReadService.read"
    assert envelope.state_versions["instrument_universe"] == "NIFTY:UNIVERSE:PHASE5"
    assert envelope.state_versions["quote"]
    assert envelope.state_versions["option_chain"]
    assert envelope.state_versions["mtf"]
    assert envelope.state_versions["features"]
    assert envelope.state_versions["risk"] == "risk:v1"
    assert envelope.selected_leg_executable_status["status"] == "EXECUTABLE"
    metrics = envelope.runtime_proof_metrics
    assert metrics["scan_time_kite_quote_calls"] == 0
    assert metrics["scan_time_historical_calls"] == 0
    assert metrics["scan_time_live_snapshot_provider_calls"] == 0
    assert metrics["scan_time_dashboard_write_calls"] == 0
    assert metrics["scan_time_repair_wait_ms"] == 0
    assert envelope.hot_path_purity["forbidden_work_detected"] is False


def test_phase5_missing_mtf_layer_fails_with_exact_reason_and_no_historical_fetch() -> None:
    envelope = _service(include_mtf=False).read(symbol="NIFTY", cycle_id="C5", decision_id="D5-MTF-MISS")
    assert envelope.trade_eligible is False
    assert "MTF_5M_NOT_READY" in envelope.reason_codes
    assert "candles" in envelope.hard_block_layers
    assert envelope.runtime_proof_metrics["scan_time_historical_calls"] == 0
    assert envelope.runtime_proof_metrics["scan_time_repair_wait_ms"] == 0


def test_phase5_snapshot_read_latency_p95_under_250ms_with_synthetic_state_stores() -> None:
    service = _service()
    samples = [service.read(symbol="NIFTY", cycle_id="C5", decision_id=f"D5-{idx}").snapshot_read_latency_ms for idx in range(80)]
    p95 = sorted(samples)[int(len(samples) * 0.95) - 1]
    assert p95 < 250.0
    assert statistics.mean(samples) < 50.0


def test_phase5_static_hot_path_purge_forbidden_operations() -> None:
    text = Path("optionedge_ai/orchestration/decision_pipeline.py").read_text(encoding="utf-8")
    assert "SnapshotReadService(" in text
    assert "DedicatedStateStoreSnapshotProvider" in text
    forbidden_area = "\n".join(
        Path(path).read_text(encoding="utf-8")
        for path in [
            "optionedge_ai/orchestration/decision_pipeline.py",
            "optionedge_ai/runtime/warm_state_preparation_worker.py",
            "optionedge_ai/state_store/decision_snapshot.py",
        ]
    )
    assert ".get_snapshot(" not in forbidden_area
    assert "historical_data(" not in forbidden_area
    assert "kite.quote(" not in forbidden_area
    assert "to_excel(" not in forbidden_area
    assert "write_text(" not in Path("optionedge_ai/state_store/decision_snapshot.py").read_text(encoding="utf-8")


def test_phase5_decision_pipeline_treats_snapshot_read_not_trade_eligible_as_authoritative_fail_fast() -> None:
    text = Path("optionedge_ai/orchestration/decision_pipeline.py").read_text(encoding="utf-8")
    assert "if decision_snapshot_envelope.diagnostic_only_late or not decision_snapshot_envelope.trade_eligible" in text
    assert "SnapshotReadService is the final" in text
    gate_idx = text.index("if decision_snapshot_envelope.diagnostic_only_late or not decision_snapshot_envelope.trade_eligible")
    data_quality_idx = text.index('with profiler.stage("data_quality")')
    assert gate_idx < data_quality_idx
    assert "DIAGNOSTIC_ONLY_SNAPSHOT_READ_NOT_TRADE_ELIGIBLE" in text


def test_phase5_run_once_does_not_use_versioned_state_store_as_current_decision_gate() -> None:
    text = Path("optionedge_ai/orchestration/decision_pipeline.py").read_text(encoding="utf-8")
    run_once = text[text.index("    def run_once("): text.index("    def _score", text.index("    def run_once(")) if "    def _score" in text[text.index("    def run_once("):] else len(text)]
    assert "SnapshotReadService.read" in run_once
    assert "versioned_state_store.read_prepared_state" not in run_once
    assert "versioned_state_store.read_bundle" not in run_once
    assert "versioned_state_store_used_as_decision_input" in run_once
    assert "current_decision_input_authority" in run_once


def test_phase5_decision_runtime_uses_hot_path_purity_guard_in_run_once() -> None:
    text = Path("optionedge_ai/orchestration/decision_pipeline.py").read_text(encoding="utf-8")
    run_once = text[text.index("    def run_once("):]
    assert "HotPathPurityGuard" in text
    assert "_phase5_hot_path_purity_guard_diagnostics" in text
    assert "phase5_hot_path_guard_violations" in run_once
    assert "BROKER_REST_QUOTE_FETCH" in text
    assert "HISTORICAL_CANDLE_FETCH" in text
    assert "FULL_OPTION_CHAIN_REBUILD" in text
    assert "DASHBOARD_WRITE" in text


def test_phase5_hot_path_purity_guard_maps_forbidden_runtime_metrics() -> None:
    service = _service()
    envelope = service.read(symbol="NIFTY", cycle_id="C5", decision_id="D5-GUARD")
    from optionedge_ai.orchestration.decision_pipeline import DecisionPipeline

    class _Settings:
        def get(self, key, default=None):
            return default

    # Build without broker/network usage. We only exercise the pure guard helper.
    pipeline = DecisionPipeline(_Settings())
    assert pipeline._phase5_hot_path_purity_guard_diagnostics(envelope) == []
    bad_metrics = dict(envelope.runtime_proof_metrics)
    bad_metrics["scan_time_historical_calls"] = 1
    from optionedge_ai.state_store.decision_snapshot import DecisionSnapshotEnvelope

    bad = DecisionSnapshotEnvelope(
        snapshot_id=envelope.snapshot_id,
        decision_id=envelope.decision_id,
        symbol=envelope.symbol,
        cycle_id=envelope.cycle_id,
        created_at=envelope.created_at,
        created_at_monotonic=envelope.created_at_monotonic,
        valid_until_monotonic=envelope.valid_until_monotonic,
        state_versions=dict(envelope.state_versions),
        freshness_ages_ms=dict(envelope.freshness_ages_ms),
        selected_leg_executable_status=dict(envelope.selected_leg_executable_status),
        mtf_readiness=dict(envelope.mtf_readiness),
        risk_readiness=dict(envelope.risk_readiness),
        broker_truth_readiness=dict(envelope.broker_truth_readiness),
        idempotency_readiness=dict(envelope.idempotency_readiness),
        readiness_state=envelope.readiness_state,
        reason_codes=tuple(envelope.reason_codes),
        snapshot_read_latency_ms=envelope.snapshot_read_latency_ms,
        trade_eligible_data_truth=envelope.trade_eligible_data_truth,
        trade_eligible=envelope.trade_eligible,
        runtime_proof_metrics=bad_metrics,
    )
    diagnostics = pipeline._phase5_hot_path_purity_guard_diagnostics(bad)
    assert diagnostics
    assert diagnostics[0]["operation"] == "HISTORICAL_CANDLE_FETCH"


def test_phase5_envelope_exposes_exact_document_mono_ns_fields() -> None:
    envelope = _service().read(symbol="NIFTY", cycle_id="C5", decision_id="D5-NS")
    payload = envelope.to_dict()
    assert payload["created_at_wall"] == payload["created_at"]
    assert isinstance(payload["created_at_mono_ns"], int)
    assert isinstance(payload["valid_until_mono_ns"], int)
    assert payload["valid_until_mono_ns"] > payload["created_at_mono_ns"]


def test_phase5_missing_dedicated_risk_broker_position_stores_fail_closed() -> None:
    universe, quote, option_chain, mtf, feature, _pos, _risk, _broker, _idem = _state_stack()
    service = SnapshotReadService(
        DedicatedStateStoreSnapshotProvider(
            instrument_universe_store=universe,
            quote_state_store=quote,
            option_chain_state_store=option_chain,
            mtf_state_store=mtf,
            feature_state_store=feature,
            position_state_store=None,
            risk_state_store=None,
            broker_truth_store=None,
            idempotency_state_store=None,
        ),
        snapshot_ttl_ms=1000,
        max_snapshot_read_ms=250,
    )
    envelope = service.read(symbol="NIFTY", cycle_id="C5", decision_id="D5-MISSING-EXEC")
    assert envelope.trade_eligible is False
    assert "position" in envelope.hard_block_layers
    assert "risk" in envelope.hard_block_layers
    assert "broker_truth" in envelope.hard_block_layers
    assert "idempotency" in envelope.hard_block_layers
    assert "POSITION_STATE_STORE_MISSING" in envelope.reason_codes
    assert "RISK_STATE_STORE_MISSING" in envelope.reason_codes
    assert "BROKER_TRUTH_STATE_STORE_MISSING" in envelope.reason_codes
    assert "IDEMPOTENCY_STATE_STORE_MISSING" in envelope.reason_codes


def test_phase5_snapshot_read_applies_broker_position_freshness_limits() -> None:
    state = {
        "state_versions": {
            "quote": "q1",
            "option_chain": "oc1",
            "candles": "c1",
            "features": "f1",
            "risk": "r1",
            "position": "p1",
            "broker_truth": "b1",
            "idempotency": "i1",
        },
        "freshness_ages_ms": {
            "quote_age_ms": 1.0,
            "selected_leg_age_ms": 1.0,
            "option_chain_age_ms": 1.0,
            "risk_age_ms": 1.0,
            "broker_truth_age_ms": 999999.0,
            "position_age_ms": 999999.0,
            "idempotency_age_ms": 1.0,
        },
        "selected_leg_executable_status": {"status": "EXECUTABLE", "executable": True},
        "risk_readiness": {"status": "READY", "approved": True},
        "broker_truth_readiness": {"status": "READY", "approved": True},
        "idempotency_readiness": {"status": "READY", "approved": True},
        "mtf_readiness": {"status": "READY"},
        "runtime_proof_metrics": {},
        "readiness_state": "READY_FOR_TRADE",
    }
    stale = SnapshotReadService(state, snapshot_ttl_ms=1000, max_snapshot_read_ms=250).read(symbol="NIFTY", cycle_id="C5", decision_id="D5-FRESHNESS")
    assert stale.trade_eligible is False
    assert "broker_truth" in stale.hard_block_layers
    assert "position" in stale.hard_block_layers
    assert "BROKER_TRUTH_FRESHNESS_STALE" in stale.reason_codes
    assert "POSITION_FRESHNESS_STALE" in stale.reason_codes


def test_phase5_no_prepared_decision_reports_snapshot_read_service_not_versioned_state() -> None:
    from optionedge_ai.orchestration.decision_pipeline import DecisionPipeline

    class _Settings:
        def get(self, key, default=None):
            return default

    pipeline = DecisionPipeline(_Settings())
    late = DecisionSnapshotEnvelope(
        snapshot_id="SNAP-LATE",
        decision_id="D-LATE",
        symbol="NIFTY",
        cycle_id="C5",
        created_at=datetime.now().isoformat(),
        created_at_monotonic=1.0,
        valid_until_monotonic=1.0,
        readiness_state="DIAGNOSTIC_ONLY_LATE",
        hard_block_layers=("deadline",),
        reason_codes=("DEADLINE_EXHAUSTED_TEST",),
        trade_eligible=False,
        diagnostic_only_late=True,
    )
    decision = pipeline._make_no_prepared_state_decision(
        instrument="NIFTY",
        decision_id="D-LATE",
        market_snapshot_id="MS-LATE",
        chain_snapshot_id="OC-LATE",
        envelope=late,
        mode="PAPER",
    )
    assert decision.data_source == "SNAPSHOT_READ_SERVICE"
    assert decision.decision_intelligence["hot_path_read_contract"] == "SNAPSHOT_READ_SERVICE_FINAL_INPUT"
    assert decision.decision_intelligence["snapshot_read_service_final_input"] is True


def test_phase5_envelope_uses_exact_readiness_vocabulary_and_metrics_aliases() -> None:
    envelope = _service(include_mtf=False).read(symbol="NIFTY", cycle_id="C5", decision_id="D5-VOCAB")
    allowed = {
        "READY_FOR_TRADE",
        "READY_DEGRADED",
        "DATA_NOT_READY_REPAIR_QUEUED",
        "SYSTEM_DEGRADED",
        "TRADE_BLOCKED_CRITICAL_STATE_MISSING",
        "DIAGNOSTIC_ONLY_LATE",
    }
    assert envelope.readiness_state in allowed
    assert envelope.readiness_state != "HARD_BLOCK"
    payload = envelope.to_dict()
    assert "snapshot_read_ms" in payload
    assert "consistency_check_ms" in payload
    assert "snapshot_read_ms" in envelope.runtime_proof_metrics
    assert "consistency_check_ms" in envelope.runtime_proof_metrics
    assert "total_hot_path_ms" in envelope.runtime_proof_metrics


def test_phase5_no_state_snapshot_fails_with_exact_phase5_readiness_state() -> None:
    envelope = SnapshotReadService({}, snapshot_ttl_ms=1000, max_snapshot_read_ms=250).read(
        symbol="NIFTY", cycle_id="C5", decision_id="D5-NO-STATE"
    )
    assert envelope.trade_eligible is False
    assert envelope.readiness_state == "TRADE_BLOCKED_CRITICAL_STATE_MISSING"
    assert "NO_PREPARED_VERSIONED_STATE" in envelope.reason_codes


def test_phase5_run_once_enforces_snapshot_valid_until_before_data_quality() -> None:
    text = Path("optionedge_ai/orchestration/decision_pipeline.py").read_text(encoding="utf-8")
    run_once = text[text.index("    def run_once("):]
    ttl_idx = run_once.index("valid_until_monotonic")
    data_quality_idx = run_once.index('with profiler.stage("data_quality")')
    assert ttl_idx < data_quality_idx
    assert "DECISION_SNAPSHOT_TTL_EXPIRED_BEFORE_DATA_QUALITY" in text
    assert "_phase5_expired_snapshot_envelope" in text


def test_phase5_support_copy_does_not_call_snapshot_read_failure_versioned_state() -> None:
    text = Path("optionedge_ai/orchestration/decision_pipeline.py").read_text(encoding="utf-8")
    block = text[text.index("    def _make_no_prepared_state_decision"): text.index("    def _make_no_prepared_chain_decision")]
    assert "SNAPSHOT_READ_SERVICE_FINAL_INPUT" in block
    assert "SnapshotReadService did not produce" in block
    assert "versioned prepared state unavailable" not in block
    assert "no prepared versioned state was available" not in block
