from optionedge_ai.intelligence.zone_oi_flow_intelligence import ZoneOIFlowIntelligenceEngine


def _candles():
    rows=[]
    price=100.0
    for i in range(12):
        rows.append({"timestamp": f"2026-06-01T09:{15+i:02d}:00", "open": price, "high": price+0.2, "low": price-0.2, "close": price+0.05, "volume": 1000, "symbol":"NIFTY"})
        price += 0.05
    rows[-1].update({"high":108, "low":99, "close":107, "volume":5000})
    return {"5m": rows}


def _oi():
    return [
        {"timestamp":"t1", "symbol":"NIFTY", "option_type":"CE", "strike":22500, "oi":1000, "oi_change":-100, "ltp":100, "ltp_change":8, "volume":2000, "underlying_price":107},
        {"timestamp":"t1", "symbol":"NIFTY", "option_type":"PE", "strike":22500, "oi":1300, "oi_change":160, "ltp":70, "ltp_change":-5, "volume":2000, "underlying_price":107},
    ]


def test_decision_metrics_include_patch4_advanced_context_and_block_risk_alignment():
    check = ZoneOIFlowIntelligenceEngine().evaluate(
        instrument="NIFTY", strategy_name="short_straddle", market={"spot_price":107}, mtf_candles=_candles(),
        chain={"option_snapshots": _oi(), "premium":120, "expected_move":150, "bid_ask_spread_pct":8, "liquidity_score":30, "theta_decay_score":85, "iv_rank":75, "days_to_expiry":0, "max_pain":107, "max_pain_status":"PUBLISHED", "max_pain_reliability":85, "india_vix":26, "india_vix_status":"PUBLISHED", "vix_source_reliability":90, "previous_vix":22, "atm_iv":12, "iv_change_pct":12},
        prediction={"premium_decay_risk":"HIGH", "max_loss":50000, "max_loss_truth_status":"VERIFIED", "available_capital":100000, "broker_margin_truth_status":"MISSING"},
    )
    assert "advanced_context" in check.metrics
    assert "max_pain_context" in check.metrics
    assert "vix_regime" in check.metrics
    assert "volatility_context" in check.metrics
    assert check.metrics["vix_regime"]["vix_regime"] == "EXTREME_VOL"
    assert check.metrics["advanced_context"]["advanced_context_decision_impact"] in {"BLOCK", "WAIT", "REDUCE"}
    assert check.action in {"WATCH", "REJECT"}
