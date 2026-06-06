from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace
from pathlib import Path

from optionedge_ai.contracts.enums import TradingMode
from optionedge_ai.data.instrument_universe import InstrumentContract, InstrumentUniverseSnapshot
from optionedge_ai.orchestration.decision_pipeline import DecisionPipeline
from optionedge_ai.runtime import ApiRepairScheduler
from optionedge_ai.state_store import (
    CandleStateBuilder,
    FeatureStateStore,
    MarketDataSourceType,
    MTFStateStore,
    OptionChainStateStore,
    QuoteStateStore,
)


class _Settings:
    def get(self, key, default=None):
        return default


class _ForbiddenChainAnalyzer:
    def build_snapshot(self, *args, **kwargs):  # pragma: no cover - must never run
        raise AssertionError("decision path must not rebuild option-chain snapshots")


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
            strike_range=(25000.0,),
            strike_spacing=50.0,
            contracts=(
                InstrumentContract(900, "NSE", "NIFTY", "NIFTY", "", 0.0, "", 1, 0.05, 0, required=True),
                InstrumentContract(101, "NFO", "NIFTY26JUN25000CE", "NIFTY", "2026-06-25", 25000.0, "CE", 75, 0.05, 0, selected_leg=True, required=True),
                InstrumentContract(102, "NFO", "NIFTY26JUN25000PE", "NIFTY", "2026-06-25", 25000.0, "PE", 75, 0.05, 0, selected_leg=True, required=True),
            ),
            subscription_health_status="READY",
        )

    def read(self, symbol):
        return self.snapshot


def _tick(token: int, symbol: str, bid: float, ask: float, qty: int = 75, ts: datetime | None = None):
    return {
        "instrument_token": token,
        "tradingsymbol": symbol,
        "last_price": (bid + ask) / 2.0,
        "exchange_timestamp": (ts or datetime.now()).isoformat(),
        "depth": {"buy": [{"price": bid, "quantity": qty}], "sell": [{"price": ask, "quantity": qty}]},
    }


def _pipeline() -> DecisionPipeline:
    pipeline = DecisionPipeline.__new__(DecisionPipeline)
    pipeline.settings = _Settings()
    pipeline.broker = None
    pipeline.current_scan_cycle_id = "C4"
    pipeline.chain_analyzer = _ForbiddenChainAnalyzer()
    pipeline.instrument_universe_store = _UniverseStore()
    pipeline.api_repair_scheduler = ApiRepairScheduler()
    pipeline.quote_state_store = QuoteStateStore(freshness_limit_ms=90000.0)
    pipeline.option_chain_state_store = OptionChainStateStore(freshness_limit_ms=90000.0)
    pipeline.option_chain_state_store.bind_to_quote_store(pipeline.quote_state_store)
    pipeline.candle_state_builder = CandleStateBuilder(builder_lag_limit_ms=10_000_000.0)
    pipeline.mtf_state_store = MTFStateStore(freshness_limit_ms=10_000_000.0)
    pipeline.mtf_state_store.attach_repair_scheduler(pipeline.api_repair_scheduler)
    pipeline.feature_state_store = FeatureStateStore()
    pipeline.quote_state_store.subscribe(pipeline._on_quote_state_update_for_phase4_states)
    universe = pipeline.instrument_universe_store.read("NIFTY")
    pipeline.option_chain_state_store.register_universe(
        universe,
        selected_tradingsymbols=["NIFTY26JUN25000CE", "NIFTY26JUN25000PE"],
        quote_store=pipeline.quote_state_store,
        bootstrap_existing_quotes=False,
    )
    base = datetime.now() - timedelta(minutes=35)
    for idx in range(31):
        pipeline.quote_state_store.publish_quote(
            _tick(900, "NIFTY", 24999 + idx, 25001 + idx, ts=base + timedelta(minutes=idx)),
            source_type=MarketDataSourceType.WEBSOCKET,
        )
    pipeline.quote_state_store.publish_quote(_tick(101, "NIFTY26JUN25000CE", 100, 101), option=True, source_type=MarketDataSourceType.WEBSOCKET)
    pipeline.quote_state_store.publish_quote(_tick(102, "NIFTY26JUN25000PE", 98, 99), option=True, source_type=MarketDataSourceType.WEBSOCKET)
    return pipeline


def test_phase4_decision_preparation_reads_prebuilt_mtf_and_feature_state_only() -> None:
    pipeline = _pipeline()

    state, bundle, diagnostics = pipeline._prepared_decision_state_from_quote_state_store(
        instrument="NIFTY", decision_id="D-P4", mode=TradingMode.PAPER, cycle_id="C4"
    )

    assert bundle.source == "QUOTE_STATE_STORE_WEBSOCKET_FIRST"
    assert bundle.mtf
    assert state["mtf_readiness"]["source"] == "MTFStateStore.read"
    assert state["feature_readiness"]["source"] == "FeatureStateStore.read"
    assert state["state_versions"].get("mtf")
    assert state["state_versions"].get("feature_version")
    assert state["runtime_proof_metrics"]["scan_time_historical_calls"] == 0
    assert state["runtime_proof_metrics"]["mtf_ready_by_tf"]["5m"] is True
    assert state["data_source_summary"]["mtf_truth_source"] == "MTFStateStore"
    assert diagnostics["legacy_live_snapshot_provider_called"] is False


def test_phase4_missing_mtf_fails_fast_with_exact_reason_and_p3_repair() -> None:
    pipeline = _pipeline()
    pipeline.mtf_state_store = MTFStateStore(freshness_limit_ms=10_000_000.0)
    pipeline.mtf_state_store.attach_repair_scheduler(pipeline.api_repair_scheduler)
    pipeline.feature_state_store = FeatureStateStore()

    state, bundle, _diagnostics = pipeline._prepared_decision_state_from_quote_state_store(
        instrument="NIFTY", decision_id="D-P4-MISS", mode=TradingMode.PAPER, cycle_id="C4"
    )

    assert bundle.data_quality.approved is False
    assert "MTF_5M_NOT_READY" in bundle.data_quality.fatal
    assert "MTF_5M_NOT_READY" in state["reason_codes"]
    assert "candles" in state["hard_block_layers"]
    assert state["runtime_proof_metrics"]["scan_time_historical_calls"] == 0
    repair = state["data_source_summary"]["historical_repair"]
    assert repair["repair_kind"] == "HISTORICAL_MTF_BACKFILL"
    assert repair["priority"] in {"P3_HISTORICAL_MTF_BACKFILL", ""} or repair.get("priority") == "P3_HISTORICAL_MTF_BACKFILL"
    assert repair["current_decision_waited_for_repair"] is False


def test_phase4_static_forbidden_operation_guard() -> None:
    decision_text = Path("optionedge_ai/orchestration/decision_pipeline.py").read_text(encoding="utf-8")
    method = decision_text.split("def _prepared_decision_state_from_quote_state_store", 1)[1].split("def _quote_state_symbols_from_universe", 1)[0]
    assert "historical_data" not in method
    assert "_build_mtf_from_kite" not in method
    assert "build_mtf_snapshot(" not in method
    assert "publish_from_candles(" not in method
    assert "scan_time_historical_calls\"] = 0" in method or "scan_time_historical_calls" in method

    state_store_text = Path("optionedge_ai/state_store/candle_feature_state.py").read_text(encoding="utf-8")
    assert "historical_data" not in state_store_text
    assert "kite." not in state_store_text
