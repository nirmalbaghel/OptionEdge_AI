from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from types import SimpleNamespace

from optionedge_ai.contracts.enums import TradingMode
from optionedge_ai.data.instrument_universe import InstrumentUniverseSnapshot, InstrumentContract
from optionedge_ai.orchestration.decision_pipeline import DecisionPipeline
from optionedge_ai.runtime.warm_state_preparation_worker import WarmStatePreparationWorker
from optionedge_ai.state_store import MarketDataSourceType, QuoteStateStore, VersionedDecisionStateStore


class _Settings:
    def __init__(self, values=None):
        self.values = dict(values or {})

    def get(self, key, default=None):
        return self.values.get(key, default)


class _ChainAnalyzer:
    def build_snapshot(self, instrument, expiry, spot, option_rows):
        return SimpleNamespace(expiry=expiry, metadata={})


class _UniverseStore:
    def __init__(self):
        self.snapshot = InstrumentUniverseSnapshot(
            symbol="NIFTY",
            readiness_state="UNIVERSE_READY",
            reason_codes=("UNIVERSE_READY",),
            snapshot_version="NIFTY:UNIVERSE:V1",
            created_at=datetime.now().isoformat(),
            selected_expiry="2026-06-25",
            nearest_expiry="2026-06-25",
            selected_atm=25000.0,
            contracts=(
                InstrumentContract(900, "NSE", "NIFTY", "NIFTY", "", 0.0, "", 1, 0.05, 0, required=True),
                InstrumentContract(101, "NFO", "NIFTY26JUN25000CE", "NIFTY", "2026-06-25", 25000.0, "CE", 75, 0.05, 0, selected_leg=True, required=True),
                InstrumentContract(102, "NFO", "NIFTY26JUN25000PE", "NIFTY", "2026-06-25", 25000.0, "PE", 75, 0.05, 0, selected_leg=True, required=True),
            ),
            subscription_health_status="READY",
        )

    def read(self, symbol):
        return self.snapshot


def _tick(token: int, symbol: str, bid: float = 100.0, ask: float = 101.0, qty: int = 75):
    return {
        "instrument_token": token,
        "tradingsymbol": symbol,
        "last_price": (bid + ask) / 2.0,
        "exchange_timestamp": datetime.now().isoformat(),
        "depth": {"buy": [{"price": bid, "quantity": qty}], "sell": [{"price": ask, "quantity": qty}]},
    }


def _pipeline() -> DecisionPipeline:
    pipeline = DecisionPipeline.__new__(DecisionPipeline)
    pipeline.settings = _Settings()
    pipeline.broker = None
    pipeline.current_scan_cycle_id = "C1"
    pipeline.chain_analyzer = _ChainAnalyzer()
    pipeline.instrument_universe_store = _UniverseStore()
    pipeline.quote_state_store = QuoteStateStore(freshness_limit_ms=7000.0)
    pipeline.quote_state_store.publish_quote(_tick(900, "NIFTY", 24999, 25001), source_type=MarketDataSourceType.WEBSOCKET)
    pipeline.quote_state_store.publish_quote(_tick(101, "NIFTY26JUN25000CE", 100, 101), source_type=MarketDataSourceType.WEBSOCKET, option=True)
    pipeline.quote_state_store.publish_quote(_tick(102, "NIFTY26JUN25000PE", 98, 99), source_type=MarketDataSourceType.WEBSOCKET, option=True)
    return pipeline


def test_phase2_memory_warm_reader_builds_prepared_state_without_live_snapshot_provider_call() -> None:
    pipeline = _pipeline()
    state, bundle, diagnostics = pipeline._prepared_decision_state_from_quote_state_store(
        instrument="NIFTY", decision_id="D1", mode=TradingMode.PAPER, cycle_id="C1"
    )

    assert bundle.source == "QUOTE_STATE_STORE_WEBSOCKET_FIRST"
    assert diagnostics["legacy_live_snapshot_provider_called"] is False
    assert diagnostics["scan_time_kite_quote_calls"] == 0
    assert state["selected_leg_executable_status"]["status"] == "EXECUTABLE"
    assert state["data_source_summary"]["warm_state_provider"] == "QuoteStateStore.current_decision_state"
    assert state["data_source_summary"]["legacy_live_snapshot_provider_called"] is False
    assert state["runtime_proof_metrics"]["scan_time_kite_quote_calls"] == 0


def test_warm_worker_uses_prepared_state_reader_and_does_not_call_snapshot_provider() -> None:
    pipeline = _pipeline()

    class ForbiddenSnapshotProvider:
        def get_snapshot(self, *args, **kwargs):  # pragma: no cover - must never run
            raise AssertionError("LiveSnapshotProvider.get_snapshot must not be called")

    worker = WarmStatePreparationWorker(
        snapshot_provider=ForbiddenSnapshotProvider(),
        state_store=VersionedDecisionStateStore(default_ttl_ms=15000),
        prepared_state_builder=pipeline._prepared_decision_state_from_bundle,
        settings=_Settings(),
        mode_provider=lambda: TradingMode.PAPER,
        prepared_state_reader=pipeline._prepared_decision_state_from_quote_state_store,
    )

    result = worker.prepare_symbol("NIFTY", cycle_id="C1", decision_id="D2")

    assert result.status == "WARM_STATE_READY"
    assert result.source == "QuoteStateStore.current_decision_state"
    assert result.diagnostics["prepared_state"]["data_source_summary"]["producer_source"] == "QuoteStateStore.current_decision_state"
    assert result.diagnostics["diagnostics"]["scan_time_kite_quote_calls"] == 0


def test_warm_worker_blocks_legacy_snapshot_provider_when_explicitly_disabled_and_reader_missing() -> None:
    class ForbiddenSnapshotProvider:
        def get_snapshot(self, *args, **kwargs):  # pragma: no cover - must never run
            raise AssertionError("legacy provider should be disabled before call")

    worker = WarmStatePreparationWorker(
        snapshot_provider=ForbiddenSnapshotProvider(),
        state_store=VersionedDecisionStateStore(default_ttl_ms=15000),
        prepared_state_builder=lambda **kwargs: {},
        settings=_Settings({"runtime.allow_legacy_snapshot_provider_warm_state": False}),
        mode_provider=lambda: TradingMode.PAPER,
    )

    result = worker.prepare_symbol("NIFTY", cycle_id="C1", decision_id="D3")

    assert result.status == "WARM_STATE_PREPARE_FAILED"
    assert "QUOTE_STATE_PREPARED_STATE_READER_NOT_ATTACHED" in result.reason


def test_warm_worker_source_contains_no_legacy_snapshot_provider_call() -> None:
    from pathlib import Path

    text = Path("optionedge_ai/runtime/warm_state_preparation_worker.py").read_text(encoding="utf-8")
    assert ".get_snapshot(" not in text
    assert "QUOTE_STATE_PREPARED_STATE_READER_NOT_ATTACHED" in text
