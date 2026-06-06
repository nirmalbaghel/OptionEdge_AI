from __future__ import annotations

import time
from pathlib import Path

from optionedge_ai.state_store import MarketDataSourceType, QuoteStateStore


def _tick(
    *,
    token: int = 101,
    symbol: str = "NIFTY26JUN25000CE",
    ltp: float = 101.0,
    bid: float = 100.5,
    ask: float = 101.5,
    bid_qty: int = 150,
    ask_qty: int = 225,
) -> dict[str, object]:
    return {
        "instrument_token": token,
        "tradingsymbol": symbol,
        "last_price": ltp,
        "exchange_timestamp": "2026-06-06T09:15:01",
        "depth": {
            "buy": [{"price": bid, "quantity": bid_qty}],
            "sell": [{"price": ask, "quantity": ask_qty}],
        },
    }


def test_quote_state_store_publishes_websocket_tick_with_real_depth() -> None:
    store = QuoteStateStore()
    quote = store.publish_quote(_tick(), option=True, source_type=MarketDataSourceType.WEBSOCKET)
    read = store.read_by_symbol("NIFTY26JUN25000CE")

    assert read is not None
    assert read.identity.instrument_token == 101
    assert read.source_type == MarketDataSourceType.WEBSOCKET
    assert read.bid == 100.5
    assert read.ask == 101.5
    assert read.bid_qty == 150
    assert read.ask_qty == 225
    assert read.executable_safe is True
    assert quote.raw_version.startswith("quote:101:")
    assert store.metrics()["scan_time_kite_quote_calls"] == 0


def test_quote_state_store_never_uses_ltp_as_fake_executable_bid_ask() -> None:
    store = QuoteStateStore()
    store.publish_quote(
        {
            "instrument_token": 102,
            "tradingsymbol": "NIFTY26JUN25000PE",
            "last_price": 88.0,
        },
        option=True,
        source_type=MarketDataSourceType.WEBSOCKET,
    )
    quote = store.read_by_symbol("NIFTY26JUN25000PE")

    assert quote is not None
    assert quote.bid is None
    assert quote.ask is None
    assert quote.ltp == 88.0
    assert quote.executable_safe is False
    assert "DEPTH_BUY_SELL_EMPTY" in quote.data_quality_reason_codes


def test_quote_state_store_selected_leg_stale_quote_hard_blocks_with_exact_reason() -> None:
    store = QuoteStateStore(freshness_limit_ms=100.0)
    store.publish_quote(
        _tick(token=103, symbol="NIFTY26JUN25100CE"),
        option=True,
        monotonic_timestamp=time.monotonic() - 1.0,
    )

    selected = store.read_selected_legs(["NIFTY26JUN25100CE"])
    leg = selected["NIFTY26JUN25100CE"]

    assert leg.status == "BLOCK"
    assert leg.executable is False
    assert "SELECTED_LEG_FRESHNESS_STALE" in leg.reason_codes
    assert leg.freshness_age_ms is not None and leg.freshness_age_ms >= 100.0


def test_quote_state_store_builds_live_data_adapter_contract_from_memory_only_quotes() -> None:
    store = QuoteStateStore()
    store.publish_quote(_tick(token=900, symbol="NIFTY", ltp=25000.0, bid=24999.5, ask=25000.5), instrument="NIFTY")
    store.publish_quote(_tick(token=201, symbol="NIFTY26JUN25000CE"), option=True)
    store.publish_quote(_tick(token=202, symbol="NIFTY26JUN25000PE", ltp=99.0, bid=98.5, ask=99.5), option=True)

    contract = store.build_contract(
        symbol="NIFTY",
        underlying_tradingsymbol="NIFTY",
        option_tradingsymbols=("NIFTY26JUN25000CE", "NIFTY26JUN25000PE"),
        selected_tradingsymbols=("NIFTY26JUN25000CE", "NIFTY26JUN25000PE"),
    )

    assert contract.readiness_state == "READY"
    assert contract.selected_legs_executable is True
    assert contract.underlying_quote is not None
    assert set(contract.option_quotes) == {"NIFTY26JUN25000CE", "NIFTY26JUN25000PE"}
    assert "quote_state_store:v1" in contract.source_versions["quote_state_store"]


def test_quote_state_store_contract_blocks_missing_selected_leg_without_generic_no_trade() -> None:
    store = QuoteStateStore()
    store.publish_quote(_tick(token=201, symbol="NIFTY26JUN25000CE"), option=True)

    contract = store.build_contract(
        symbol="NIFTY",
        option_tradingsymbols=("NIFTY26JUN25000CE",),
        selected_tradingsymbols=("NIFTY26JUN25000CE", "NIFTY26JUN25000PE"),
    )

    assert contract.readiness_state == "BLOCK"
    assert "SELECTED_LEG_QUOTE_MISSING" in contract.data_quality_reason_codes
    assert "NO_TRADE" not in contract.data_quality_reason_codes


def test_quote_state_store_static_contract_has_no_broker_rest_quote_dependency() -> None:
    text = Path("optionedge_ai/state_store/live_data_contracts.py").read_text(encoding="utf-8")

    assert ".quote(" not in text
    assert "kite.quote" not in text
    assert "KiteConnect" not in text


def test_websocket_feed_publishes_ticks_into_quote_state_store() -> None:
    text = Path("optionedge_ai/data/websocket_feed.py").read_text(encoding="utf-8")

    assert "quote_state_store: QuoteStateStore | None = None" in text
    assert "self.quote_state_store.publish_many" in text
    assert "MarketDataSourceType.WEBSOCKET" in text


def test_quote_state_store_preserves_five_level_depth_for_executable_replay() -> None:
    store = QuoteStateStore()
    tick = _tick()
    tick["depth"] = {
        "buy": [
            {"price": 100.5 - i * 0.05, "quantity": 100 + i, "orders": 1 + i}
            for i in range(7)
        ],
        "sell": [
            {"price": 101.5 + i * 0.05, "quantity": 200 + i, "orders": 2 + i}
            for i in range(7)
        ],
    }
    store.publish_quote(tick, option=True, source_type=MarketDataSourceType.WEBSOCKET)
    quote = store.read_by_symbol("NIFTY26JUN25000CE")
    selected = store.read_selected_legs(["NIFTY26JUN25000CE"])["NIFTY26JUN25000CE"]

    assert quote is not None
    assert len(quote.depth_buy_levels) == 5
    assert len(quote.depth_sell_levels) == 5
    assert quote.depth_buy_levels[0]["price"] == 100.5
    assert quote.depth_sell_levels[0]["quantity"] == 200
    assert len(selected.depth_buy_levels) == 5
    assert selected.executable is True


class _RepairScheduler:
    def __init__(self) -> None:
        self.calls = []

    def submit_repair(self, **kwargs):
        self.calls.append(kwargs)

        class _Result:
            def to_dict(self_inner):
                return {
                    "accepted": True,
                    "reason": "ACCEPTED",
                    "dedupe_key": kwargs.get("dedupe_key", ""),
                    "priority": "P1_SELECTED_LEG_QUOTE_DEPTH",
                }

        return _Result()


def test_quote_state_store_queues_selected_leg_repair_without_waiting_for_current_decision() -> None:
    store = QuoteStateStore()
    scheduler = _RepairScheduler()
    store.attach_repair_scheduler(scheduler)
    store.publish_quote(_tick(token=201, symbol="NIFTY26JUN25000CE"), option=True)

    contract = store.build_contract(
        symbol="NIFTY",
        selected_tradingsymbols=("NIFTY26JUN25000CE", "NIFTY26JUN25000PE"),
    )

    assert contract.readiness_state == "BLOCK"
    assert contract.repair_requests["repair_queued"] is True
    assert contract.repair_requests["current_decision_waited_for_quote_repair"] is False
    assert scheduler.calls
    assert scheduler.calls[0]["repair_kind"] == "SELECTED_LEG_QUOTE_DEPTH"
    assert store.metrics()["current_decision_waited_for_quote_repair"] is False
