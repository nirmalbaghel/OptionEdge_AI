from pathlib import Path

from optionedge_ai.options_intelligence.live_option_chain_data_truth import LiveOptionChainDataTruthEngine
from optionedge_ai.options_intelligence import OptionChainIntelligenceBuilder


class _Settings:
    def __init__(self, base):
        self.base = str(base)
    def get(self, key, default=None):
        values = {
            "storage.csv.base_path": self.base,
            "option_chain.min_rows": 3,
            "option_chain.required_depth_each_side": 1,
            "risk.stale_feed_seconds": 999999,
            "greeks.risk_free_rate": 0.065,
            "greeks.fallback_iv": 0.18,
        }
        return values.get(key, default)


def _rows():
    out = []
    for strike in (55000, 55100, 55200):
        out.append({
            "strike": strike,
            "ce_ltp": max(1, 180 - (strike - 55000) / 2),
            "pe_ltp": max(1, 60 + (strike - 55000) / 2),
            "ce_bid": 1.0,
            "ce_ask": 1.5,
            "pe_bid": 1.0,
            "pe_ask": 1.5,
            "ce_volume": 1000,
            "pe_volume": 1200,
            "ce_oi": 10000 + strike,
            "pe_oi": 12000 + strike,
            "ce_tradingsymbol": f"BANKNIFTY26MAY{strike}CE",
            "pe_tradingsymbol": f"BANKNIFTY26MAY{strike}PE",
            "ce_instrument_token": 1000 + strike,
            "pe_instrument_token": 2000 + strike,
        })
    return out


def test_unified_option_chain_truth_persists_rows_and_dashboard_uses_same_source(tmp_path):
    engine = LiveOptionChainDataTruthEngine(_Settings(tmp_path), base_log_path=tmp_path)
    snap = engine.build_from_raw_rows(instrument="BANKNIFTY", expiry="2026-12-31", spot=55120, rows=_rows(), persist=True)
    assert snap.gate.approved is True
    assert snap.data_status == "LIVE_FULL"
    assert (tmp_path / "live_option_chain").exists()
    assert (tmp_path / "option_data_truth_gate").exists()

    data = {"live_option_chain": snap.rows}
    payload = OptionChainIntelligenceBuilder().build(
        instrument="BANKNIFTY",
        data=data,
        decisions=[],
        candidates=[],
        predictions=[{"instrument": "BANKNIFTY", "spot": 55120, "timestamp": snap.timestamp}],
        volatility_rows=[],
        data_truth_legs=[{"instrument": "BANKNIFTY", "strike": 99999, "option_type": "CE", "price": 999}],
        strike_rows=[{"instrument": "BANKNIFTY", "legs": "[]"}],
        trade_legs=[{"instrument": "BANKNIFTY", "strike": 99999, "option_type": "PE", "price": 999}],
    )
    assert payload["summary"][0]["data_status"] == "LIVE_FULL"
    assert payload["summary"][0]["data_source"].startswith("unified_live_option_chain")
    assert all(row["strike"] != 99999 for row in payload["chain"])
    assert payload["summary"][0]["pcr"] != ""
    assert payload["summary"][0]["max_pain"] != ""
    assert payload["summary"][0]["atm_iv"] != ""


def test_unified_option_chain_truth_blocks_partial_rows(tmp_path):
    engine = LiveOptionChainDataTruthEngine(_Settings(tmp_path), base_log_path=tmp_path)
    snap = engine.build_from_raw_rows(instrument="BANKNIFTY", expiry="2026-12-31", spot=55120, rows=[{"strike": 55100, "ce_ltp": 1}], persist=False)
    assert snap.gate.approved is False
    assert snap.data_status == "LIVE_PARTIAL_EXECUTION_BLOCKED"
    assert "Insufficient live option-chain ladder" in "; ".join(snap.gate.fatal)
