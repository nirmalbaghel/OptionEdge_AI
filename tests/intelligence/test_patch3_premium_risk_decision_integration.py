from optionedge_ai.intelligence.zone_oi_flow_intelligence import ZoneOIFlowIntelligenceEngine


def _candles():
    return {"5m": [
        {"timestamp": "2026-06-01T09:15:00", "open": 100, "high": 101, "low": 99, "close": 100, "volume": 1000, "symbol": "NIFTY"},
        {"timestamp": "2026-06-01T09:20:00", "open": 100, "high": 102, "low": 99.5, "close": 101.5, "volume": 1500, "symbol": "NIFTY"},
        {"timestamp": "2026-06-01T09:25:00", "open": 101.5, "high": 110, "low": 101, "close": 109, "volume": 5000, "symbol": "NIFTY"},
    ]}


def _oi():
    return [
        {"timestamp": "2026-06-01T09:20:00", "symbol": "NIFTY", "strike": 22500, "option_type": "CE", "oi": 1000, "oi_change": -120, "ltp": 100, "ltp_change": 8, "volume": 2500, "underlying_price": 109},
        {"timestamp": "2026-06-01T09:20:00", "symbol": "NIFTY", "strike": 22500, "option_type": "PE", "oi": 1500, "oi_change": 160, "ltp": 80, "ltp_change": -5, "volume": 2300, "underlying_price": 109},
    ]


def test_decision_metrics_include_patch3_risk_truth_and_block_bad_trade():
    engine = ZoneOIFlowIntelligenceEngine()
    check = engine.evaluate(
        instrument="NIFTY",
        strategy_name="bull_call_spread",
        market={"spot_price": 109},
        mtf_candles=_candles(),
        chain={"option_snapshots": _oi(), "premium": 120, "expected_move": 160, "bid_ask_spread_pct": 8, "liquidity_score": 30, "theta_decay_score": 85, "iv_rank": 75, "days_to_expiry": 0},
        prediction={"premium_decay_risk": "HIGH", "max_loss": 1200, "max_loss_truth_status": "VERIFIED", "available_capital": 200000},
    )
    assert "premium_risk" in check.metrics
    assert "expiry_risk" in check.metrics
    assert "spread_value_exit_governance" in check.metrics
    assert check.metrics["premium_risk"]["premium_decision_impact"] == "BLOCK"
    assert check.action in {"WATCH", "REJECT"}


def test_missing_premium_data_creates_insufficient_explanation_not_fake_confidence():
    check = ZoneOIFlowIntelligenceEngine().evaluate(instrument="NIFTY", strategy_name="bull_call_spread", market={"spot_price": 109}, mtf_candles=_candles(), chain={"option_snapshots": _oi()}, prediction={})
    assert check.metrics["premium_risk"]["data_quality"] in {"INSUFFICIENT", "PARTIAL"}
    assert check.metrics["premium_risk"]["premium_decision_impact"] in {"WAIT", "NEUTRAL", "REDUCE"}
