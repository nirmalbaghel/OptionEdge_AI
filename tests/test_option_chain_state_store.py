from __future__ import annotations

import time
from pathlib import Path

from optionedge_ai.broker.instrument_master import KiteInstrumentMaster
from optionedge_ai.data.instrument_universe import InstrumentUniverseBuilder
from optionedge_ai.state_store import OptionChainStateStore, QuoteStateStore


def _write_instruments(path: Path) -> None:
    rows = [
        "instrument_token,exchange_token,tradingsymbol,name,last_price,expiry,strike,tick_size,lot_size,instrument_type,segment,exchange",
    ]
    token = 1000
    for strike in range(24800, 25250, 50):
        for option_type in ("CE", "PE"):
            token += 1
            rows.append(
                f"{token},{token},NIFTY26JUN{strike}{option_type},NIFTY,0,2026-06-25,{strike},0.05,75,{option_type},NFO-OPT,NFO"
            )
    path.write_text("\n".join(rows), encoding="utf-8")


def _universe(tmp_path: Path, *, window: int = 2):
    path = tmp_path / "instruments.csv"
    _write_instruments(path)
    master = KiteInstrumentMaster(str(path))
    assert master.load_from_cache() > 0
    return InstrumentUniverseBuilder(master, default_strike_window=window).build("NIFTY", spot_price=25010)


def _publish_contract_quote(
    store: QuoteStateStore,
    contract,
    *,
    ltp: float = 100.0,
    bid: float = 99.5,
    ask: float = 100.5,
    stale: bool = False,
) -> None:
    store.publish_quote(
        {
            "instrument_token": contract.instrument_token,
            "tradingsymbol": contract.tradingsymbol,
            "last_price": ltp,
            "exchange_timestamp": "2026-06-06T09:15:01",
            "depth": {
                "buy": [{"price": bid, "quantity": 75}],
                "sell": [{"price": ask, "quantity": 75}],
            },
        },
        instrument=contract.underlying,
        option=True,
        monotonic_timestamp=(time.monotonic() - 1.0) if stale else None,
    )


def test_option_chain_state_store_builds_ready_snapshot_from_universe_and_quote_store(tmp_path: Path) -> None:
    universe = _universe(tmp_path, window=1)
    quote_store = QuoteStateStore()
    for contract in universe.contracts:
        _publish_contract_quote(quote_store, contract)
    selected = tuple(c.tradingsymbol for c in universe.contracts if c.strike == universe.selected_atm)

    chain_store = OptionChainStateStore()
    snapshot = chain_store.publish_from_universe_and_quotes(
        universe=universe,
        quote_store=quote_store,
        selected_tradingsymbols=selected,
    )

    assert snapshot.readiness_state == "READY"
    assert snapshot.trade_eligible_data_truth is True
    assert snapshot.coverage is not None
    assert snapshot.coverage.coverage_status == "OK"
    assert snapshot.coverage.coverage_ratio == 1.0
    assert len(snapshot.rows) == len(universe.strike_range)
    assert snapshot.scan_time_full_option_chain_rebuilds == 0
    assert snapshot.scan_time_kite_quote_calls == 0


def test_option_chain_state_store_degrades_non_selected_gaps_without_blocking_selected_truth(tmp_path: Path) -> None:
    universe = _universe(tmp_path, window=2)
    quote_store = QuoteStateStore()
    selected_contracts = [c for c in universe.contracts if c.strike == universe.selected_atm]
    for contract in selected_contracts:
        _publish_contract_quote(quote_store, contract)

    snapshot = OptionChainStateStore().publish_from_universe_and_quotes(
        universe=universe,
        quote_store=quote_store,
        selected_tradingsymbols=tuple(c.tradingsymbol for c in selected_contracts),
    )

    assert snapshot.readiness_state == "DEGRADED"
    assert snapshot.trade_eligible_data_truth is True
    assert "option_chain_coverage" in snapshot.degraded_layers
    assert "OPTION_CHAIN_COVERAGE_PARTIAL" in snapshot.reason_codes
    assert "NO_TRADE" not in snapshot.reason_codes


def test_option_chain_state_store_hard_blocks_stale_selected_leg(tmp_path: Path) -> None:
    universe = _universe(tmp_path, window=1)
    quote_store = QuoteStateStore(freshness_limit_ms=100.0)
    selected_contracts = [c for c in universe.contracts if c.strike == universe.selected_atm]
    for index, contract in enumerate(selected_contracts):
        _publish_contract_quote(quote_store, contract, stale=(index == 0))

    snapshot = OptionChainStateStore().publish_from_universe_and_quotes(
        universe=universe,
        quote_store=quote_store,
        selected_tradingsymbols=tuple(c.tradingsymbol for c in selected_contracts),
    )

    assert snapshot.readiness_state == "HARD_BLOCK"
    assert snapshot.trade_eligible_data_truth is False
    assert "selected_leg_quote" in snapshot.hard_block_layers
    assert "SELECTED_LEG_FRESHNESS_STALE" in snapshot.reason_codes


def test_option_chain_state_store_prepared_state_fragment_uses_memory_snapshot(tmp_path: Path) -> None:
    universe = _universe(tmp_path, window=1)
    quote_store = QuoteStateStore()
    for contract in universe.contracts:
        _publish_contract_quote(quote_store, contract)
    chain_store = OptionChainStateStore()
    snapshot = chain_store.publish_from_universe_and_quotes(universe=universe, quote_store=quote_store)

    fragment = chain_store.prepared_state_fragment("NIFTY")

    assert fragment["state_versions"]["option_chain"] == snapshot.snapshot_version
    assert fragment["_prepared_option_chain_snapshot"] is snapshot
    assert fragment["freshness_ages_ms"]["option_chain_age_ms"] >= 0.0


def test_option_chain_state_store_static_contract_has_no_full_rebuild_or_broker_rest_calls() -> None:
    text = Path("optionedge_ai/state_store/option_chain_state.py").read_text(encoding="utf-8")

    assert "OptionChainAnalyzer" not in text
    assert ".build_snapshot(" not in text
    assert ".quote(" not in text
    assert "kite.quote" not in text
    assert "KiteConnect" not in text
