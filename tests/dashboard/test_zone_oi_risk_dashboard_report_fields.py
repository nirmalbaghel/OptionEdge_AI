from optionedge_ai.realtime_dashboard.zone_oi_flow_intelligence import ZoneOIFlowDashboardBuilder


def test_dashboard_payload_contains_patch3_risk_fields_and_no_dummy_values():
    payload = ZoneOIFlowDashboardBuilder().build(
        selected_symbol="NIFTY",
        candle_rows=[{"symbol": "NIFTY", "timestamp": "2026-06-01T09:15:00", "open": 100, "high": 101, "low": 99, "close": 100, "volume": 1000}, {"symbol": "NIFTY", "timestamp": "2026-06-01T09:20:00", "open": 100, "high": 105, "low": 99, "close": 104, "volume": 5000}],
        option_rows=[{"symbol": "NIFTY", "option_type": "CE", "oi": 1000, "oi_change": -100, "ltp": 100, "ltp_change": 8, "volume": 2000, "underlying_price": 104, "premium": 110, "expected_move": 160, "bid_ask_spread_pct": 7, "liquidity_score": 35, "theta_decay_score": 80, "iv_rank": 70, "days_to_expiry": 0}],
        decision_rows=[{"symbol": "NIFTY", "strategy": "bull_call_spread", "max_loss": 1200, "max_loss_truth_status": "VERIFIED", "available_capital": 200000}],
        exit_rows=[{"symbol": "NIFTY", "trade_id": "T1", "entry_spread_value": 100, "current_spread_value": 15, "fill_verified": "YES", "protection_status": "VERIFIED", "price_status": "OK"}],
    ).to_dict()
    row = payload["summary"][0]
    for field in ["premium_trap_status", "theta_decay_risk", "expiry_risk_status", "spread_value_health", "strategy_risk_governance_status", "broker_truth_exit_precedence"]:
        assert field in row
        assert row[field] not in {"DUMMY", "FAKE"}
    assert payload["safety_contract"]["broker_kite_call"] is False
    assert payload["exit_monitoring_rows"][0]["hard_spread_sl_status"] == "HIT"
