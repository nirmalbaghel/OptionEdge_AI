from optionedge_ai.realtime_dashboard.zone_oi_flow_intelligence import ZoneOIFlowDashboardBuilder


def test_replay_rows_include_patch3_risk_state_without_lookahead():
    payload = ZoneOIFlowDashboardBuilder().build(
        selected_symbol="NIFTY",
        candle_rows=[{"symbol": "NIFTY", "timestamp": "2026-06-01T09:15:00", "open": 100, "high": 101, "low": 99, "close": 100, "volume": 1000}],
        option_rows=[{"symbol": "NIFTY", "option_type": "CE", "oi": 1000, "oi_change": 100, "ltp": 100, "volume": 1000, "premium": 80, "expected_move": 180, "bid_ask_spread_pct": 2, "liquidity_score": 75}],
        decision_rows=[{"symbol": "NIFTY", "strategy": "bull_call_spread", "max_loss": 1000, "max_loss_truth_status": "VERIFIED"}],
    ).to_dict()
    row = payload["replay_rows"][0]
    assert row["no_lookahead_source_time"] == row["candle_time"]
    assert "premium_trap_at_candle" in row
    assert "expiry_risk_at_candle" in row
    assert "spread_value_exit_state_at_candle" in row
    assert "strategy_risk_state_at_candle" in row
