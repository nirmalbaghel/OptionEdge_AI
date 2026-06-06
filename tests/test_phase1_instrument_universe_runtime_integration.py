from __future__ import annotations

from types import SimpleNamespace

from optionedge_ai.contracts.enums import TradingMode
from optionedge_ai.orchestration.decision_pipeline import DecisionPipeline
from optionedge_ai.runtime.warm_state_preparation_worker import WarmStatePreparationWorker
from optionedge_ai.state_store import VersionedDecisionStateStore


class _Store:
    def __init__(self, snapshot):
        self.snapshot = snapshot

    def read(self, symbol):
        assert symbol == "NIFTY"
        return self.snapshot


class _UniverseSnapshot:
    readiness_state = "UNIVERSE_READY"

    def to_dict(self):
        return {
            "symbol": "NIFTY",
            "readiness_state": "UNIVERSE_READY",
            "reason_codes": ["UNIVERSE_READY"],
            "snapshot_version": "NIFTY:UNIVERSE:V1",
            "universe_snapshot_version": "NIFTY:UNIVERSE:V1",
            "subscription_plan_version": "NIFTY:UNIVERSE:V1:contracts=2",
            "subscription_health_status": "READY",
            "scan_time_instrument_resolve_calls": 0,
        }


class _ChainAnalyzer:
    def build_snapshot(self, *args, **kwargs):
        return SimpleNamespace(snapshot_id="CHAIN-1")


def _bundle():
    dq = SimpleNamespace(
        approved=True,
        fatal=[],
        missing_fields=[],
        diagnostics={},
        feed_age_seconds=0.5,
        stage_timings_ms={},
    )
    market = SimpleNamespace(
        spot_price=25000,
        metadata={"snapshot_id": "MS1", "quote_key": "Q1", "source": "TEST"},
    )
    rows = [
        {
            "selection_role": "SELECTED",
            "ce_tradingsymbol": "NIFTY26JUN25000CE",
            "ce_bid": 100,
            "ce_ask": 101,
            "ce_bid_qty": 75,
            "ce_ask_qty": 75,
            "ce_quote_freshness": 0.5,
            "pe_tradingsymbol": "NIFTY26JUN25000PE",
            "pe_bid": 100,
            "pe_ask": 101,
            "pe_bid_qty": 75,
            "pe_ask_qty": 75,
            "pe_quote_freshness": 0.5,
        }
    ]
    return SimpleNamespace(market=market, data_quality=dq, option_rows=rows, mtf={"5m": [{"timestamp": "2026-06-05T10:00:00"}]}, expiry="2026-06-25", source="TEST")


def test_decision_prepared_state_reads_published_instrument_universe_without_hot_path_build() -> None:
    pipeline = DecisionPipeline.__new__(DecisionPipeline)
    pipeline.chain_analyzer = _ChainAnalyzer()
    pipeline.instrument_universe_store = _Store(_UniverseSnapshot())

    state = pipeline._prepared_decision_state_from_bundle(
        instrument="NIFTY",
        decision_id="D1",
        bundle=_bundle(),
        mode=TradingMode.PAPER,
    )

    assert state["state_versions"]["instrument_universe"] == "NIFTY:UNIVERSE:V1"
    assert state["instrument_universe_readiness"]["status"] == "READY"
    assert state["instrument_universe_readiness"]["scan_time_instrument_resolve_calls"] == 0
    assert state["data_source_summary"]["subscription_plan_version"] == "NIFTY:UNIVERSE:V1:contracts=2"


def test_warm_state_preparation_hook_requires_websocket_prepared_state_reader() -> None:
    calls = []

    class Provider:
        def get_snapshot(self, symbol, deadline_context=None):
            calls.append(("provider", symbol))
            return _bundle()

    def hook(**kwargs):
        calls.append(("hook", kwargs["symbol"]))
        return {"status": "INSTRUMENT_UNIVERSE_PUBLISHED", "universe_snapshot_version": "V1"}

    def builder(**kwargs):
        calls.append(("builder", kwargs["instrument"]))
        return {"snapshot_id": "SNAP-D1", "decision_id": kwargs["decision_id"], "state_versions": {"quote": "Q1"}}

    worker = WarmStatePreparationWorker(
        snapshot_provider=Provider(),
        state_store=VersionedDecisionStateStore(),
        prepared_state_builder=builder,
        pre_state_publish_hook=hook,
    )
    result = worker.prepare_symbol("NIFTY", cycle_id="C1", decision_id="D1")

    assert result.status == "WARM_STATE_PREPARE_FAILED"
    assert "QUOTE_STATE_PREPARED_STATE_READER_NOT_ATTACHED" in result.reason
    assert calls == []

def test_app_orchestrator_marks_warming_then_promotes_on_atm_shift(tmp_path) -> None:
    from types import SimpleNamespace
    from pathlib import Path
    from optionedge_ai.orchestration.app_orchestrator import AppOrchestrator
    from optionedge_ai.data.instrument_universe import InstrumentUniverseBuilder, InstrumentUniverseStore
    from optionedge_ai.data.subscription_planner import SubscriptionPlanner
    from optionedge_ai.broker.instrument_master import KiteInstrumentMaster

    csv_path = tmp_path / "instruments.csv"
    rows = [
        "instrument_token,exchange_token,tradingsymbol,name,last_price,expiry,strike,tick_size,lot_size,instrument_type,segment,exchange",
    ]
    token = 5000
    for strike in range(24900, 25200, 50):
        for option_type in ("CE", "PE"):
            token += 1
            rows.append(f"{token},{token},NIFTY26JUN{strike}{option_type},NIFTY,0,2026-06-25,{strike},0.05,75,{option_type},NFO-OPT,NFO")
    csv_path.write_text("\n".join(rows), encoding="utf-8")
    master = KiteInstrumentMaster(str(csv_path))
    assert master.load_from_cache() > 0

    app = AppOrchestrator.__new__(AppOrchestrator)
    app.instrument_universe_store = InstrumentUniverseStore()
    app.instrument_universe_builder = InstrumentUniverseBuilder(master, default_strike_window=1)
    app.subscription_planner = SubscriptionPlanner(max_total_tokens=20, max_full_depth_tokens=10)
    app.logs = SimpleNamespace(log=lambda *args, **kwargs: None)

    first_bundle = SimpleNamespace(
        market=SimpleNamespace(spot_price=25005, metadata={}),
        option_rows=[{"selection_role": "SELECTED", "ce_tradingsymbol": "NIFTY26JUN25000CE", "pe_tradingsymbol": "NIFTY26JUN25000PE"}],
        expiry="2026-06-25",
    )
    first = app._prepare_instrument_universe_from_bundle(symbol="NIFTY", bundle=first_bundle, cycle_id="C1", decision_id="D1")
    assert first["transition_event"] == "INITIAL_UNIVERSE_BUILD"
    assert first["readiness_state"] == "UNIVERSE_READY"

    second_bundle = SimpleNamespace(
        market=SimpleNamespace(spot_price=25060, metadata={}),
        option_rows=[{"selection_role": "SELECTED", "ce_tradingsymbol": "NIFTY26JUN25050CE", "pe_tradingsymbol": "NIFTY26JUN25050PE"}],
        expiry="2026-06-25",
    )
    second = app._prepare_instrument_universe_from_bundle(symbol="NIFTY", bundle=second_bundle, cycle_id="C2", decision_id="D2")
    assert second["transition_event"] in {"ATM_SHIFT", "SELECTED_LEG_CHANGE"}
    assert second["readiness_transition"] == "WARMING_TO_UNIVERSE_READY"
    assert second["scan_time_instrument_resolve_calls"] == 0
    assert app.instrument_universe_store.read("NIFTY").readiness_state == "UNIVERSE_READY"


def test_app_orchestrator_marks_warming_for_websocket_reconnect(tmp_path) -> None:
    from types import SimpleNamespace
    from optionedge_ai.orchestration.app_orchestrator import AppOrchestrator
    from optionedge_ai.data.instrument_universe import InstrumentUniverseBuilder, InstrumentUniverseStore
    from optionedge_ai.data.subscription_planner import SubscriptionPlanner
    from optionedge_ai.broker.instrument_master import KiteInstrumentMaster

    csv_path = tmp_path / "instruments.csv"
    rows = [
        "instrument_token,exchange_token,tradingsymbol,name,last_price,expiry,strike,tick_size,lot_size,instrument_type,segment,exchange",
    ]
    token = 7000
    for strike in range(24950, 25100, 50):
        for option_type in ("CE", "PE"):
            token += 1
            rows.append(f"{token},{token},NIFTY26JUN{strike}{option_type},NIFTY,0,2026-06-25,{strike},0.05,75,{option_type},NFO-OPT,NFO")
    csv_path.write_text("\n".join(rows), encoding="utf-8")
    master = KiteInstrumentMaster(str(csv_path))
    master.load_from_cache()

    app = AppOrchestrator.__new__(AppOrchestrator)
    app.instrument_universe_store = InstrumentUniverseStore()
    app.instrument_universe_builder = InstrumentUniverseBuilder(master, default_strike_window=1)
    app.subscription_planner = SubscriptionPlanner(max_total_tokens=20, max_full_depth_tokens=10)
    app.logs = SimpleNamespace(log=lambda *args, **kwargs: None)
    base_bundle = SimpleNamespace(market=SimpleNamespace(spot_price=25000, metadata={}), option_rows=[], expiry="2026-06-25")
    app._prepare_instrument_universe_from_bundle(symbol="NIFTY", bundle=base_bundle, cycle_id="C1", decision_id="D1")
    reconnect_bundle = SimpleNamespace(market=SimpleNamespace(spot_price=25000, metadata={"websocket_reconnected": True}), option_rows=[], expiry="2026-06-25")
    result = app._prepare_instrument_universe_from_bundle(symbol="NIFTY", bundle=reconnect_bundle, cycle_id="C2", decision_id="D2")
    assert result["transition_event"] == "WEBSOCKET_RECONNECT"
    assert result["readiness_transition"] == "WARMING_TO_UNIVERSE_READY"
    assert result["scan_time_instrument_resolve_calls"] == 0
