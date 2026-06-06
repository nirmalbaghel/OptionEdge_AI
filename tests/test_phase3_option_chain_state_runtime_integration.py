from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

from optionedge_ai.contracts.enums import TradingMode
from optionedge_ai.data.instrument_universe import InstrumentContract, InstrumentUniverseSnapshot
from optionedge_ai.orchestration.decision_pipeline import DecisionPipeline
from optionedge_ai.state_store import MarketDataSourceType, OptionChainStateStore, QuoteStateStore


class _Settings:
    def get(self, key, default=None):
        return default


class _ForbiddenChainAnalyzer:
    def build_snapshot(self, *args, **kwargs):  # pragma: no cover - must never run
        raise AssertionError("OptionChainAnalyzer.build_snapshot must not run in Phase 3 scan-cycle preparation")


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


def _tick(token: int, symbol: str, bid: float, ask: float, qty: int = 75):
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
    pipeline.chain_analyzer = _ForbiddenChainAnalyzer()
    pipeline.instrument_universe_store = _UniverseStore()
    pipeline.quote_state_store = QuoteStateStore(freshness_limit_ms=7000.0)
    pipeline.option_chain_state_store = OptionChainStateStore(freshness_limit_ms=7000.0)
    pipeline.option_chain_state_store.bind_to_quote_store(pipeline.quote_state_store)
    universe = pipeline.instrument_universe_store.read("NIFTY")
    pipeline.option_chain_state_store.register_universe(
        universe,
        selected_tradingsymbols=["NIFTY26JUN25000CE", "NIFTY26JUN25000PE"],
        quote_store=pipeline.quote_state_store,
        bootstrap_existing_quotes=False,
    )
    pipeline.quote_state_store.publish_quote(_tick(900, "NIFTY", 24999, 25001), source_type=MarketDataSourceType.WEBSOCKET)
    pipeline.quote_state_store.publish_quote(_tick(101, "NIFTY26JUN25000CE", 100, 101), option=True, source_type=MarketDataSourceType.WEBSOCKET)
    pipeline.quote_state_store.publish_quote(_tick(102, "NIFTY26JUN25000PE", 98, 99), option=True, source_type=MarketDataSourceType.WEBSOCKET)
    return pipeline


def test_phase3_memory_preparation_uses_option_chain_state_store_without_full_rebuild() -> None:
    pipeline = _pipeline()

    state, bundle, diagnostics = pipeline._prepared_decision_state_from_quote_state_store(
        instrument="NIFTY", decision_id="D-P3", mode=TradingMode.PAPER, cycle_id="C1"
    )

    chain = state["_prepared_option_chain_snapshot"]
    assert chain.schema_version == "option_chain_state_snapshot.v1"
    assert state["data_source_summary"]["option_chain_truth_source"] == "OptionChainStateStore"
    assert state["data_source_summary"]["raw_option_rows_build_calls_in_scan"] == 0
    assert state["option_chain_readiness"]["source"] == "OptionChainStateStore.read"
    assert state["option_chain_readiness"]["selected_leg_executable_status"] == "EXECUTABLE"
    source = __import__("pathlib").Path("optionedge_ai/orchestration/decision_pipeline.py").read_text(encoding="utf-8")
    method = source.split("def _prepared_decision_state_from_quote_state_store", 1)[1].split("def _quote_state_symbols_from_universe", 1)[0]
    assert "publish_from_universe_and_quotes" not in method
    assert state["runtime_proof_metrics"]["scan_time_full_option_chain_rebuilds"] == 0
    assert diagnostics["legacy_live_snapshot_provider_called"] is False


def test_phase3_option_chain_state_separates_selected_hard_gate_from_non_selected_degradation() -> None:
    pipeline = _pipeline()
    universe = pipeline.instrument_universe_store.read("NIFTY")
    snapshot = pipeline.option_chain_state_store.publish_from_universe_and_quotes(
        universe=universe,
        quote_store=pipeline.quote_state_store,
        selected_tradingsymbols=["NIFTY26JUN25000CE", "NIFTY26JUN25000PE"],
        source_type=MarketDataSourceType.WEBSOCKET,
    )

    assert snapshot.readiness_state in {"READY", "DEGRADED"}
    assert "selected_leg_quote" not in snapshot.hard_block_layers
    assert snapshot.coverage.coverage_ratio == 1.0
    assert snapshot.scan_time_full_option_chain_rebuilds == 0
