from __future__ import annotations

from pathlib import Path

from optionedge_ai.broker.instrument_master import KiteInstrumentMaster
from optionedge_ai.data.instrument_universe import (
    InstrumentUniverseBuilder,
    InstrumentUniverseStore,
    UniverseReadinessState,
)
from optionedge_ai.data.subscription_planner import SubscriptionMode, SubscriptionPlanner


def _write_instruments(path: Path, *, missing_banknifty: bool = False, duplicate_token: bool = False) -> None:
    rows = [
        "instrument_token,exchange_token,tradingsymbol,name,last_price,expiry,strike,tick_size,lot_size,instrument_type,segment,exchange",
    ]
    token = 1000
    for strike in range(24600, 25450, 50):
        for option_type in ("CE", "PE"):
            token += 1
            rows.append(
                f"{token},{token},NIFTY26JUN{strike}{option_type},NIFTY,0,2026-06-25,{strike},0.05,75,{option_type},NFO-OPT,NFO"
            )
    if not missing_banknifty:
        for strike in range(55500, 56600, 100):
            for option_type in ("CE", "PE"):
                token += 1
                actual_token = 3001 if duplicate_token and strike in {56000, 56100} else token
                rows.append(
                    f"{actual_token},{actual_token},BANKNIFTY26JUN{strike}{option_type},BANKNIFTY,0,2026-06-25,{strike},0.05,35,{option_type},NFO-OPT,NFO"
                )
    path.write_text("\n".join(rows), encoding="utf-8")


def _master(tmp_path: Path, **kwargs: object) -> KiteInstrumentMaster:
    csv_path = tmp_path / "instruments.csv"
    _write_instruments(csv_path, **kwargs)
    master = KiteInstrumentMaster(str(csv_path))
    assert master.load_from_cache() > 0
    return master


def test_instrument_universe_builder_prebuilds_nifty_snapshot_without_scan_time_resolution(tmp_path: Path) -> None:
    builder = InstrumentUniverseBuilder(_master(tmp_path), default_strike_window=2)
    snapshot = builder.build("NIFTY", spot_price=25012)

    assert snapshot.symbol == "NIFTY"
    assert snapshot.readiness_state == UniverseReadinessState.UNIVERSE_READY.value
    assert snapshot.selected_expiry == "2026-06-25"
    assert snapshot.selected_atm == 25000
    assert snapshot.strike_spacing == 50
    assert snapshot.lot_size == 75
    assert snapshot.tick_size == 0.05
    assert len(snapshot.contracts) == 10
    assert snapshot.scan_time_instrument_resolve_calls == 0
    assert snapshot.subscription_plan_version.startswith(snapshot.snapshot_version)
    assert "UNIVERSE_READY" in snapshot.reason_codes


def test_instrument_universe_store_publish_read_and_metrics(tmp_path: Path) -> None:
    builder = InstrumentUniverseBuilder(_master(tmp_path), default_strike_window=1)
    store = InstrumentUniverseStore()
    published = builder.build_and_publish(store, "BANKNIFTY", spot_price=56040)

    assert store.read("NIFTYBANK") is published
    metrics = store.metrics("BANKNIFTY")
    assert metrics["readiness_state"] == UniverseReadinessState.UNIVERSE_READY.value
    assert metrics["scan_time_instrument_resolve_calls"] == 0
    assert metrics["subscription_health_status"] == "READY"


def test_instrument_universe_builder_marks_warming_without_spot_not_generic_no_trade(tmp_path: Path) -> None:
    builder = InstrumentUniverseBuilder(_master(tmp_path), default_strike_window=1)
    snapshot = builder.build("NIFTY", spot_price=None)

    assert snapshot.readiness_state == UniverseReadinessState.WARMING.value
    assert "ATM_NOT_AVAILABLE_WITHOUT_SPOT_PRICE" in snapshot.reason_codes
    assert "NO_TRADE" not in snapshot.reason_codes
    assert snapshot.scan_time_instrument_resolve_calls == 0


def test_subscription_planner_builds_from_universe_snapshot(tmp_path: Path) -> None:
    builder = InstrumentUniverseBuilder(_master(tmp_path), default_strike_window=2)
    snapshot = builder.build("NIFTY", spot_price=25012, selected_tradingsymbols=("NIFTY26JUN25100PE",))
    planner = SubscriptionPlanner(
        max_full_depth_tokens=4,
        max_total_tokens=20,
        max_full_depth_atm_distance=0,
        far_token_mode=SubscriptionMode.QUOTE,
    )

    plan = planner.build_from_universe(snapshot)

    selected = next(c for c in snapshot.contracts if c.tradingsymbol == "NIFTY26JUN25100PE")
    assert selected.instrument_token in plan.full_tokens
    assert len(plan.full_tokens) == 3
    assert len(plan.quote_tokens) == 7
    assert plan.readiness_state == "READY"


def test_subscription_planner_blocks_missing_universe() -> None:
    planner = SubscriptionPlanner()
    plan = planner.build_from_universe(None)

    assert plan.readiness_state == "BLOCKED"
    assert "INSTRUMENT_UNIVERSE_MISSING" in plan.reason_codes


def test_instrument_universe_blocks_unsupported_symbol(tmp_path: Path) -> None:
    builder = InstrumentUniverseBuilder(_master(tmp_path), default_strike_window=1)
    snapshot = builder.build("FINNIFTY", spot_price=1000)

    assert snapshot.readiness_state == UniverseReadinessState.HALTED.value
    assert "UNSUPPORTED_UNIVERSE_SYMBOL" in snapshot.reason_codes


def test_instrument_universe_reports_reused_token_warnings(tmp_path: Path) -> None:
    builder = InstrumentUniverseBuilder(_master(tmp_path, duplicate_token=True), default_strike_window=1)
    snapshot = builder.build("BANKNIFTY", spot_price=56040)

    assert snapshot.readiness_state == UniverseReadinessState.DEGRADED.value
    assert any(reason.startswith("REUSED_TOKEN:") for reason in snapshot.reason_codes)
    assert snapshot.stale_or_reused_token_warnings


def test_decision_pipeline_does_not_build_instrument_universe_in_hot_path() -> None:
    text = Path("optionedge_ai/orchestration/decision_pipeline.py").read_text(encoding="utf-8")

    assert "InstrumentUniverseBuilder" not in text
    assert "build_and_publish" not in text
    assert "scan_time_instrument_resolve_calls += 1" not in text
