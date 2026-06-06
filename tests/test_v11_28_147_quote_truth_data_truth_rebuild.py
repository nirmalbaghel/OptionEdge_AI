from __future__ import annotations

import importlib
import json
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

import yaml

from optionedge_ai.core.data_truth_envelope import OptionQuoteFreshnessClassifier
from optionedge_ai.core.quote_truth_status import DataTruthStatus, QuoteTruthStatus
from optionedge_ai.decisioning.decision_truth_guard import DecisionTruthGuard
from optionedge_ai.options_intelligence.live_option_chain_data_truth import LiveOptionChainDataTruthEngine


class Settings:
    def __init__(self, data=None):
        self.data = data or {}

    def get(self, key, default=None):
        cur = self.data
        for part in key.split("."):
            if isinstance(cur, dict) and part in cur:
                cur = cur[part]
            else:
                return default
        return cur


def _ts(age_seconds: float) -> str:
    return (datetime.now() - timedelta(seconds=float(age_seconds))).isoformat(timespec="seconds")


def row(strike, ce_age=1.0, pe_age=1.0, ce_bid=10, ce_ask=11, pe_bid=10, pe_ask=11):
    return {
        "strike": strike,
        "ce_tradingsymbol": f"NIFTY{int(strike)}CE",
        "pe_tradingsymbol": f"NIFTY{int(strike)}PE",
        "ce_instrument_token": int(strike) * 10 + 1,
        "pe_instrument_token": int(strike) * 10 + 2,
        "ce_quote_freshness": ce_age,
        "pe_quote_freshness": pe_age,
        "ce_quote_received_at": _ts(ce_age),
        "pe_quote_received_at": _ts(pe_age),
        "ce_quote_timestamp": _ts(ce_age),
        "pe_quote_timestamp": _ts(pe_age),
        "ce_exchange_timestamp": _ts(ce_age),
        "pe_exchange_timestamp": _ts(pe_age),
        "ce_bid": ce_bid,
        "ce_ask": ce_ask,
        "pe_bid": pe_bid,
        "pe_ask": pe_ask,
        "ce_bid_qty": 50,
        "ce_ask_qty": 50,
        "pe_bid_qty": 50,
        "pe_ask_qty": 50,
        "ce_depth_status": "OK" if ce_bid and ce_ask else "MISSING",
        "pe_depth_status": "OK" if pe_bid and pe_ask else "MISSING",
        "ce_oi": 1000,
        "pe_oi": 1000,
        "ce_iv": 0.18,
        "pe_iv": 0.18,
        "ce_delta": 0.5,
        "pe_delta": -0.5,
        "ce_ltp": 10.5,
        "pe_ltp": 10.5,
    }


def settings():
    return Settings({
        "risk": {"stale_feed_seconds": 5},
        "option_chain": {"min_rows": 3, "required_depth_each_side": 1, "atm_band_strikes_per_side": 0},
        "quote_truth": {"selected_leg_max_age_seconds": 5, "non_selected_row_max_age_seconds": 30, "require_selected_bid_ask": True, "require_selected_bid_ask_quantity": True},
        "quant_scenario": {"allow_config_fallback_iv": False},
        "data": {"allow_last_trade_time_as_quote_timestamp": False},
    })


def _test_log_path() -> str:
    return str(Path(tempfile.gettempdir()) / "oe-test-logs")


def test_one_stale_non_selected_row_does_not_block_full_symbol():
    rows = [row(100), row(150), row(200, ce_age=12.0)]
    summary = OptionQuoteFreshnessClassifier(selected_max_age_seconds=5, non_selected_max_age_seconds=30).classify(rows=rows, atm=100, atm_band_strikes_per_side=0)
    assert summary.data_truth_status == DataTruthStatus.LIVE_FULL.value or summary.data_truth_status == DataTruthStatus.LIVE_DEGRADED_NON_EXECUTABLE.value
    assert summary.trade_eligible_data_truth is True
    assert summary.fatal_quote_row_count == 0


def test_non_selected_missing_bid_ask_is_excluded_and_scan_continues():
    rows = [row(100), row(150, ce_bid=0, ce_ask=0)]
    summary = OptionQuoteFreshnessClassifier(selected_max_age_seconds=5, non_selected_max_age_seconds=30).classify(rows=rows, atm=100, atm_band_strikes_per_side=0)
    assert summary.data_truth_status == DataTruthStatus.LIVE_DEGRADED_NON_EXECUTABLE.value
    assert summary.excluded_non_selected_count >= 1
    assert summary.trade_eligible_data_truth is True


def test_stale_selected_or_atm_candidate_blocks_trade():
    rows = [row(100, ce_age=9.0), row(150)]
    summary = OptionQuoteFreshnessClassifier(selected_max_age_seconds=5, non_selected_max_age_seconds=30).classify(rows=rows, atm=100, atm_band_strikes_per_side=0)
    assert summary.data_truth_status == DataTruthStatus.LIVE_PARTIAL_EXECUTION_BLOCKED.value
    assert summary.trade_eligible_data_truth is False
    assert summary.fatal_quote_row_count >= 1


def test_missing_selected_bid_ask_blocks_trade():
    rows = [row(100, ce_bid=0, ce_ask=0), row(150)]
    summary = OptionQuoteFreshnessClassifier(selected_max_age_seconds=5, non_selected_max_age_seconds=30).classify(rows=rows, atm=100, atm_band_strikes_per_side=0)
    assert summary.trade_eligible_data_truth is False
    assert any(item["status"] == QuoteTruthStatus.MISSING_BID_ASK_FATAL.value for item in summary.row_truth)


def test_live_option_chain_gate_allows_degraded_non_selected_rows():
    engine = LiveOptionChainDataTruthEngine(settings(), base_log_path=_test_log_path())
    rows = [row(100), row(150), row(200, ce_age=12.0)]
    snap = engine.build_from_raw_rows(instrument="NIFTY", expiry="2026-06-04", spot=100, rows=rows, persist=False)
    assert snap.gate.approved is True
    assert snap.data_status in {DataTruthStatus.LIVE_FULL.value, DataTruthStatus.LIVE_DEGRADED_NON_EXECUTABLE.value}
    assert not any("Stale option quote rows detected" in x for x in snap.gate.fatal)


def test_live_option_chain_gate_does_not_block_on_non_selected_missing_depth_or_greeks():
    engine = LiveOptionChainDataTruthEngine(settings(), base_log_path=_test_log_path())
    rows = [row(100), row(150, ce_bid=0, ce_ask=0, pe_bid=0, pe_ask=0), row(200)]
    snap = engine.build_from_raw_rows(instrument="NIFTY", expiry="2026-06-04", spot=100, rows=rows, persist=False)
    assert snap.gate.approved is True
    assert snap.data_status == DataTruthStatus.LIVE_DEGRADED_NON_EXECUTABLE.value
    assert snap.gate.selected_leg_truth_status == QuoteTruthStatus.SELECTED_LEG_EXECUTABLE_OK.value
    assert snap.gate.excluded_non_selected_count >= 1
    assert not snap.gate.fatal


def test_live_option_chain_gate_blocks_required_stale_quote():
    engine = LiveOptionChainDataTruthEngine(settings(), base_log_path=_test_log_path())
    rows = [row(100, ce_age=12.0), row(150), row(200)]
    snap = engine.build_from_raw_rows(instrument="NIFTY", expiry="2026-06-04", spot=100, rows=rows, persist=False)
    assert snap.gate.approved is False
    assert snap.data_status == DataTruthStatus.LIVE_PARTIAL_EXECUTION_BLOCKED.value
    assert snap.gate.fatal


def test_decision_truth_guard_does_not_block_degraded_non_executable_status():
    guard = DecisionTruthGuard(settings())
    class Bundle:
        option_rows = [row(100), row(150, ce_bid=0, ce_ask=0)]
        data_quality = type("DQ", (), {"feed_age_seconds": 1.0, "source": "TEST", "approved": True, "fatal": [], "stale_symbols": []})()
    market = type("M", (), {"metadata": {"option_chain_gate_approved": True, "option_chain_data_status": "LIVE_DEGRADED_NON_EXECUTABLE", "option_chain_gate_reason": "non-selected excluded", "quote_truth_status": "NON_SELECTED_ROW_EXCLUDED"}})()
    result = guard.evaluate_pre_strategy(bundle=Bundle(), market=market, chain=None, data_ok=True, data_reasons=[], volatility_report=None)
    assert result.approved is True
    assert not any("OPTION_CHAIN_TRUTH_BLOCK" in r for r in result.reasons)


def test_decision_truth_guard_does_not_block_fallback_iv_on_excluded_non_selected_rows():
    guard = DecisionTruthGuard(settings())
    rows = [
        row(100),
        {
            **row(150, ce_bid=0, ce_ask=0, pe_bid=0, pe_ask=0),
            "ce_iv_source": "FALLBACK_CONFIG",
            "pe_iv_source": "FALLBACK_CONFIG",
            "ce_quote_truth_relevance": "NON_SELECTED",
            "pe_quote_truth_relevance": "NON_SELECTED",
            "ce_quote_truth_excluded": True,
            "pe_quote_truth_excluded": True,
            "row_quality": "LIVE_PARTIAL",
        },
    ]
    class Bundle:
        option_rows = rows
        data_quality = type("DQ", (), {"feed_age_seconds": 1.0, "source": "TEST", "approved": True, "fatal": [], "stale_symbols": []})()
    market = type("M", (), {"metadata": {"option_chain_gate_approved": True, "option_chain_data_status": "LIVE_DEGRADED_NON_EXECUTABLE", "option_chain_gate_reason": "non-selected excluded"}})()
    result = guard.evaluate_pre_strategy(bundle=Bundle(), market=market, chain=None, data_ok=True, data_reasons=[], volatility_report=None)
    assert result.approved is True
    assert not any("FALLBACK_IV_BLOCK" in r for r in result.reasons)


def test_import_smoke_and_config_launch_json_parse():
    for module_name in [
        "optionedge_ai.core.scan_status",
        "optionedge_ai.core.decision_envelope",
        "optionedge_ai.core.quote_truth_status",
        "optionedge_ai.core.data_truth_envelope",
        "optionedge_ai.options_intelligence.live_option_chain_data_truth",
    ]:
        importlib.import_module(module_name)
    with open("config/app_config.yaml", "r", encoding="utf-8") as f:
        yaml.safe_load(f)
    with open(".vscode/launch.json", "r", encoding="utf-8") as f:
        json.load(f)


def test_no_ltp_to_bid_ask_fallback_in_new_modules():
    for rel in ["optionedge_ai/core/data_truth_envelope.py", "optionedge_ai/options_intelligence/live_option_chain_data_truth.py"]:
        text = Path(rel).read_text(encoding="utf-8")
        lowered = text.lower()
        assert "ltp as bid" not in lowered
        assert "ltp as ask" not in lowered
        assert "bid = ltp" not in lowered
        assert "ask = ltp" not in lowered
