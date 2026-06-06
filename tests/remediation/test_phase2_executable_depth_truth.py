from __future__ import annotations

from optionedge_ai.data.quote_depth_parser import QuoteDepthParser
from optionedge_ai.data.live_snapshot_provider import LiveSnapshotProvider
from optionedge_ai.options_intelligence.live_option_chain_data_truth import LiveOptionChainDataTruthEngine
from tests.remediation.test_phase1_static_live_snapshot_cache import Settings, FakeKite, FakeKiteMissingDepth, _instruments


class Phase2Settings(Settings):
    def __init__(self):
        super().__init__()
        self.values.update({
            "risk.stale_feed_seconds": 9999999,
            "option_chain.min_rows": 1,
            "option_chain.required_depth_each_side": 1,
            "option_chain.atm_band_strikes_per_side": 1,
            "option_chain.require_full_chain_depth": False,
            "quant_scenario.allow_config_fallback_iv": True,
        })


def test_quote_depth_parser_depth_present():
    result = QuoteDepthParser.parse({"depth": {"buy": [{"price": 10.0, "quantity": 75}], "sell": [{"price": 10.5, "quantity": 100}]}})
    assert result.status == "OK"
    assert result.best_bid == 10.0
    assert result.best_ask == 10.5
    assert result.bid_qty == 75
    assert result.ask_qty == 100
    assert result.executable_spread == 0.5
    assert result.spread_pct is not None


def test_quote_depth_parser_depth_missing_does_not_use_ltp_as_bid_ask():
    result = QuoteDepthParser.parse({"last_price": 123.45, "depth": {"buy": [], "sell": []}})
    assert result.status == "MISSING"
    assert result.missing_reason == "DEPTH_BUY_SELL_EMPTY"
    assert result.best_bid is None
    assert result.best_ask is None


def test_quote_depth_parser_invalid_spread():
    result = QuoteDepthParser.parse({"depth": {"buy": [{"price": 12.0, "quantity": 75}], "sell": [{"price": 11.5, "quantity": 100}]}})
    assert result.status == "INVALID"
    assert result.missing_reason == "BEST_ASK_BELOW_BID"
    assert result.executable_spread == -0.5


def test_snapshot_path_uses_depth_parser_and_emits_row_metadata():
    provider = LiveSnapshotProvider(Phase2Settings())
    rows = provider._build_rows_from_master_and_quote(FakeKiteMissingDepth(), _instruments(), "NIFTY", "2026-06-04", 24000.0, {})
    assert rows
    row = rows[0]
    assert row["ce_ltp"] == 123.45
    assert row["ce_bid"] == 0.0
    assert row["ce_ask"] == 0.0
    assert row["ce_depth_status"] == "MISSING"
    assert row["ce_missing_depth_reason"] == "DEPTH_BUY_SELL_EMPTY"
    assert row["ce_depth_buy_present"] is False
    assert row["ce_depth_sell_present"] is False
    assert row["ce_executable_spread"] == ""
    assert row["ce_spread_pct"] == ""


def test_option_chain_gate_reports_tiered_depth_diagnostics_for_missing_depth():
    provider = LiveSnapshotProvider(Phase2Settings())
    rows = provider._build_rows_from_master_and_quote(FakeKiteMissingDepth(), _instruments(), "NIFTY", "2026-06-04", 24000.0, {})
    engine = LiveOptionChainDataTruthEngine(Phase2Settings(), base_log_path="/tmp/oe_phase2_logs")
    snapshot = engine.build_from_raw_rows(instrument="NIFTY", expiry="2026-06-04", spot=24000.0, rows=rows, persist=False)
    gate = snapshot.gate
    assert gate.approved is False
    assert gate.full_chain_health == "PARTIAL"
    assert gate.atm_band_health == "PARTIAL"
    assert gate.selected_leg_health == "NOT_SELECTED_PRE_STRATEGY"
    assert gate.missing_depth_row_count > 0
    assert gate.missing_depth_sample
    sample = gate.missing_depth_sample[0]
    for key in ["tradingsymbol", "strike", "side", "instrument_token", "ltp_present", "depth_buy_present", "depth_sell_present", "quote_timestamp", "missing_reason"]:
        assert key in sample
    assert any("DATA_UNSAFE_BID_ASK_DEPTH_MISSING" in f for f in gate.fatal)




def test_missing_depth_does_not_generate_ltp_derived_greeks():
    provider = LiveSnapshotProvider(Phase2Settings())
    rows = provider._build_rows_from_master_and_quote(FakeKiteMissingDepth(), _instruments(), "NIFTY", "2026-06-04", 24000.0, {})
    engine = LiveOptionChainDataTruthEngine(Phase2Settings(), base_log_path="/tmp/oe_phase2_logs")
    snapshot = engine.build_from_raw_rows(instrument="NIFTY", expiry="2026-06-04", spot=24000.0, rows=rows, persist=False)
    row = snapshot.rows[0]
    assert row["ce_ltp"] == 123.45
    assert row["ce_mid"] == ""
    assert row["ce_iv"] == ""
    assert row["ce_iv_source"] == "UNSAFE_DEPTH_NOT_EXECUTABLE"
    assert row["ce_greeks_status"] == "UNSAFE_DEPTH_NOT_EXECUTABLE"
    assert row["ce_delta"] == ""
    assert snapshot.gate.approved is False
    assert any("DATA_UNSAFE_BID_ASK_DEPTH_MISSING" in f for f in snapshot.gate.fatal)


def test_option_chain_gate_accepts_full_depth_and_keeps_tier_fields():
    provider = LiveSnapshotProvider(Phase2Settings())
    rows = provider._build_rows_from_master_and_quote(FakeKite(), _instruments(), "NIFTY", "2026-06-04", 24000.0, {})
    engine = LiveOptionChainDataTruthEngine(Phase2Settings(), base_log_path="/tmp/oe_phase2_logs")
    snapshot = engine.build_from_raw_rows(instrument="NIFTY", expiry="2026-06-04", spot=24000.0, rows=rows, persist=False)
    gate = snapshot.gate
    assert gate.full_chain_health == "OK"
    assert gate.atm_band_health == "OK"
    assert gate.selected_leg_health == "NOT_SELECTED_PRE_STRATEGY"
    assert gate.missing_depth_row_count == 0
    assert gate.invalid_spread_count == 0

class _ExecutionLeg:
    instrument = "NIFTY"
    tradingsymbol = "NIFTY26JUN24000CE"
    exchange = "NFO"
    instrument_token = 111
    expiry = "2026-06-04"
    strike = 24000.0
    option_type = "CE"
    transaction = "BUY"
    quantity = 75
    lot_size = 75
    price = 123.45


class _ExecutionPlan:
    instrument = "NIFTY"
    strategy_name = "test_spread"
    legs = [_ExecutionLeg()]


class _BrokerKiteDepthMissing:
    def quote(self, symbols):
        return {
            symbols[0]: {
                "last_price": 123.45,
                "timestamp": "2026-06-02T10:30:00",
                "depth": {"buy": [], "sell": []},
            }
        }


class _BrokerDepthMissing:
    _kite = _BrokerKiteDepthMissing()


def test_market_data_truth_engine_uses_shared_depth_parser_and_does_not_use_ltp_as_mid():
    from optionedge_ai.data_truth.market_data_truth_engine import MarketDataTruthEngine

    settings = Phase2Settings()
    settings.values.update({
        "data_truth.enabled": True,
        "data_truth.require_broker_quote_on_execution": True,
        "data_truth.max_quote_age_seconds": 9999999,
        "data_truth.min_data_truth_score": 0,
    })
    engine = MarketDataTruthEngine(settings)
    result = engine.evaluate_execution_plan(plan=_ExecutionPlan(), broker=_BrokerDepthMissing(), chain=None, mtf=None, market=None)
    assert result.approved is False
    assert result.legs
    leg = result.legs[0]
    assert leg.ltp == 123.45
    assert leg.bid == 0.0
    assert leg.ask == 0.0
    assert leg.mid == 0.0
    assert any("BROKER_BID_ASK_INVALID" in reason and "DEPTH_BUY_SELL_EMPTY" in reason for reason in leg.reasons)
    leg_diag = result.checks[-2].diagnostics["legs"][0]
    assert leg_diag["depth_status"] == "MISSING"
    assert leg_diag["missing_depth_reason"] == "DEPTH_BUY_SELL_EMPTY"
    assert leg_diag["depth_buy_present"] is False
    assert leg_diag["depth_sell_present"] is False
