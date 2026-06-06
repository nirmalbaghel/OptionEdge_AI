from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from optionedge_ai.contracts.enums import OptionType, TransactionType, OrderType, TradingMode
from optionedge_ai.contracts.models import EntrySignal, ExecutionPlan, OptionChainSnapshot, OptionLeg, RiskRewardResult
from optionedge_ai.data_truth import MarketDataTruthEngine, OptionChainQualityEngine, QuoteFreshnessValidator, WebSocketBrokerCrossValidator


class Settings(dict):
    def get(self, key, default=None):
        cur = self
        for part in key.split('.'):
            if isinstance(cur, dict) and part in cur:
                cur = cur[part]
            else:
                return default
        return cur


def _settings(**overrides):
    base = {
        "data_truth": {
            "enabled": True,
            "fail_closed": True,
            "min_data_truth_score": 50,
            "max_quote_age_seconds": 10,
            "require_broker_quote_on_execution": False,
            "require_websocket_for_execution": False,
            "require_depth": True,
            "min_option_chain_rows": 1,
            "require_instrument_token": True,
            "require_lot_size": True,
            "max_bid_ask_spread_pct": 5.0,
        },
        "broker": {"instrument_cache_path": "data/instruments/kite_instruments.csv", "instrument_master_max_age_minutes": 10**9, "auto_refresh_instruments_if_stale": False, "block_trading_when_instrument_master_stale": False},
    }
    for k, v in overrides.items():
        base[k] = v
    return Settings(base)


def _chain(ts=None, bid=10.0, ask=10.2, ltp=10.1, depth=100):
    ts = ts or datetime.now().isoformat()
    return OptionChainSnapshot(
        datetime.now(), "BANKNIFTY", "2026-05-28", 50000.0,
        [{
            "strike": 50000.0,
            "ce_ltp": ltp,
            "ce_bid": bid,
            "ce_ask": ask,
            "ce_bid_qty": depth,
            "ce_ask_qty": depth,
            "ce_instrument_token": 12345,
            "ce_lot_size": 30,
            "ce_quote_timestamp": ts,
            "pe_ltp": 9.8,
            "pe_bid": 9.6,
            "pe_ask": 10.0,
            "pe_bid_qty": depth,
            "pe_ask_qty": depth,
            "pe_instrument_token": 12346,
            "pe_lot_size": 30,
            "pe_quote_timestamp": ts,
        }],
    )


def _leg(qty=30):
    return OptionLeg("BANKNIFTY", "2026-05-28", 50000.0, OptionType.CE, TransactionType.BUY, qty, price=10.1, tradingsymbol="BANKNIFTY2652850000CE", instrument_token=12345, lot_size=30)


def _plan():
    return ExecutionPlan(TradingMode.PAPER, "bull_call_spread", "BANKNIFTY", [_leg()], OrderType.LIMIT, "MIS", EntrySignal(datetime.now(), True, "BUY", 10.1, 9.0, 12.0, ["test"]), RiskRewardResult(100, 50, 2.0, [], 0.55, 20, True, "ok"))


def test_quote_freshness_blocks_stale_timestamp():
    old = datetime.now() - timedelta(seconds=30)
    res = QuoteFreshnessValidator(max_age_seconds=5).evaluate(old, label="leg")
    assert not res.approved
    assert "STALE_QUOTE" in res.reason


def test_option_chain_quality_blocks_missing_depth():
    engine = OptionChainQualityEngine(_settings())
    chain = _chain(depth=0)
    check, legs = engine.evaluate(chain, _plan())
    assert not check.approved
    assert any("INSUFFICIENT_DEPTH" in r for r in check.diagnostics["reasons"])
    assert legs[0].status == "BLOCK"


def test_market_data_truth_approves_clean_chain_context():
    settings = _settings()
    engine = MarketDataTruthEngine(settings)
    result = engine.evaluate_decision_context(instrument="BANKNIFTY", market=type("M", (), {"spot_price": 50000.0, "timestamp": datetime.now(), "metadata": {"timestamp": datetime.now().isoformat()}})(), chain=_chain(), mtf={}, strike=_plan(), broker=None)
    assert result.approved
    assert result.reliability in {"SAFE", "DEGRADED"}
    assert result.data_truth_score >= 50


def test_market_data_truth_blocks_stale_selected_leg_quote():
    settings = _settings()
    engine = MarketDataTruthEngine(settings)
    stale = (datetime.now() - timedelta(seconds=60)).isoformat()
    result = engine.evaluate_decision_context(instrument="BANKNIFTY", market=type("M", (), {"spot_price": 50000.0, "timestamp": datetime.now(), "metadata": {"timestamp": datetime.now().isoformat()}})(), chain=_chain(ts=stale), mtf={}, strike=_plan(), broker=None)
    assert not result.approved
    assert "STALE_QUOTE" in " ".join(result.reasons)


def test_websocket_required_blocks_when_feed_missing():
    settings = _settings(data_truth={"require_websocket_for_execution": True, "max_websocket_age_seconds": 5})
    check = WebSocketBrokerCrossValidator(settings).evaluate(None, [_leg()])
    assert not check.approved
    assert "WEBSOCKET_FEED_NOT_AVAILABLE" in check.reason
