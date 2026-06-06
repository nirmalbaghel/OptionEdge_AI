from __future__ import annotations

from types import SimpleNamespace

from optionedge_ai.contracts.enums import TradingMode
from optionedge_ai.data.market_data_ingestion_service import MarketDataIngestionService
from optionedge_ai.orchestration.decision_pipeline import DecisionPipeline
from optionedge_ai.state_store import MarketDataSourceType, QuoteStateRecord, QuoteStateStore


class _Store:
    def read(self, symbol):
        return SimpleNamespace(to_dict=lambda: {
            "symbol": symbol,
            "readiness_state": "UNIVERSE_READY",
            "reason_codes": ["UNIVERSE_READY"],
            "snapshot_version": f"{symbol}:UNIVERSE:V1",
            "universe_snapshot_version": f"{symbol}:UNIVERSE:V1",
            "subscription_plan_version": f"{symbol}:SUBSCRIPTION:V1",
            "subscription_health_status": "READY",
            "scan_time_instrument_resolve_calls": 0,
        })


class _ChainAnalyzer:
    def build_snapshot(self, *args, **kwargs):
        return SimpleNamespace(snapshot_id="CHAIN-1")


def _tick(token: int, symbol: str, bid: float = 100.0, ask: float = 101.0, qty: int = 75):
    return {
        "instrument_token": token,
        "tradingsymbol": symbol,
        "last_price": (bid + ask) / 2.0,
        "exchange_timestamp": "2026-06-06T09:15:01",
        "depth": {
            "buy": [{"price": bid, "quantity": qty}],
            "sell": [{"price": ask, "quantity": qty}],
        },
    }


def _bundle():
    dq = SimpleNamespace(approved=True, fatal=[], missing_fields=[], diagnostics={}, feed_age_seconds=0.2, stage_timings_ms={})
    market = SimpleNamespace(spot_price=25000, metadata={"snapshot_id": "MS1", "quote_key": "LEGACY_REST_QUOTE", "source": "KITE_REST"})
    rows = [{
        "selection_role": "SELECTED",
        "ce_tradingsymbol": "NIFTY26JUN25000CE",
        "ce_bid": 1,
        "ce_ask": 9999,
        "ce_bid_qty": 1,
        "ce_ask_qty": 1,
        "pe_tradingsymbol": "NIFTY26JUN25000PE",
        "pe_bid": 1,
        "pe_ask": 9999,
        "pe_bid_qty": 1,
        "pe_ask_qty": 1,
    }]
    return SimpleNamespace(market=market, data_quality=dq, option_rows=rows, mtf={"5m": [{"timestamp": "2026-06-06T10:00:00"}]}, expiry="2026-06-25", source="KITE_REST")


def _pipeline_with_store(store: QuoteStateStore):
    pipeline = DecisionPipeline.__new__(DecisionPipeline)
    pipeline.chain_analyzer = _ChainAnalyzer()
    pipeline.instrument_universe_store = _Store()
    pipeline.quote_state_store = store
    pipeline.broker = None
    pipeline.current_scan_cycle_id = "C1"
    return pipeline


def test_quote_state_record_alias_exists_for_phase2_contract() -> None:
    assert QuoteStateRecord is not None


def test_market_data_ingestion_service_updates_quote_state_store_from_websocket_ticks() -> None:
    store = QuoteStateStore()
    ingestion = MarketDataIngestionService(store)
    ingestion.ingest_websocket_ticks([_tick(1, "NIFTY26JUN25000CE")])
    metrics = ingestion.metrics()

    assert store.read_by_symbol("NIFTY26JUN25000CE") is not None
    assert metrics["quote_state_update_count"] == 1
    assert metrics["quote_store_scan_time_kite_quote_calls"] == 0
    assert metrics["current_decision_waited_for_quote_repair"] is False


def test_decision_prepared_state_uses_quote_state_store_not_legacy_option_rows_for_selected_leg_truth() -> None:
    store = QuoteStateStore()
    store.publish_quote(_tick(900, "NIFTY", bid=24999.0, ask=25001.0), instrument="NIFTY", source_type=MarketDataSourceType.WEBSOCKET)
    store.publish_quote(_tick(101, "NIFTY26JUN25000CE", bid=100.0, ask=101.0), option=True, source_type=MarketDataSourceType.WEBSOCKET)
    store.publish_quote(_tick(102, "NIFTY26JUN25000PE", bid=98.0, ask=99.0), option=True, source_type=MarketDataSourceType.WEBSOCKET)
    pipeline = _pipeline_with_store(store)

    state = pipeline._prepared_decision_state_from_bundle(instrument="NIFTY", decision_id="D1", bundle=_bundle(), mode=TradingMode.PAPER)

    assert state["selected_leg_executable_status"]["status"] == "EXECUTABLE"
    assert state["selected_leg_executable_status"]["source"] == "QuoteStateStore"
    assert state["state_versions"]["quote"].startswith("quote_state_store:v1")
    assert state["data_source_summary"]["decision_quote_truth_source"] == "QuoteStateStore"
    assert state["data_source_summary"]["quote_state_metrics"]["scan_time_kite_quote_calls"] == 0
    assert state["data_source_summary"]["current_decision_waited_for_quote_repair"] is False
    assert "LEGACY_REST_QUOTE" not in state["state_versions"]["quote"]


def test_decision_prepared_state_blocks_rest_repair_quote_as_current_decision_truth() -> None:
    store = QuoteStateStore()
    store.publish_quote(_tick(900, "NIFTY", bid=24999.0, ask=25001.0), instrument="NIFTY", source_type=MarketDataSourceType.WEBSOCKET)
    store.publish_quote(_tick(101, "NIFTY26JUN25000CE"), option=True, source_type=MarketDataSourceType.REST_REPAIR)
    store.publish_quote(_tick(102, "NIFTY26JUN25000PE"), option=True, source_type=MarketDataSourceType.REST_REPAIR)
    pipeline = _pipeline_with_store(store)

    state = pipeline._prepared_decision_state_from_bundle(instrument="NIFTY", decision_id="D2", bundle=_bundle(), mode=TradingMode.PAPER)

    assert state["selected_leg_executable_status"]["status"] == "BLOCK"
    assert "selected_leg_quote_depth" in state["hard_block_layers"]
    assert "SELECTED_LEG_SOURCE_NOT_CURRENT_DECISION_ELIGIBLE" in state["reason_codes"]
    assert state["data_source_summary"]["quote_state_metrics"]["current_decision_waited_for_quote_repair"] is False
