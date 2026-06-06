from optionedge_ai.realtime_dashboard.zone_oi_flow_intelligence import build_zone_oi_flow_intelligence


def test_replay_contains_patch4_fields_and_no_lookahead_time():
    candles=[{"timestamp":"2026-06-01T09:15:00","symbol":"NIFTY","open":100,"high":101,"low":99,"close":100,"volume":1000}]
    payload = build_zone_oi_flow_intelligence(selected_symbol="NIFTY", candle_rows=candles, option_rows=[], context_rows=[], decision_rows=[], exit_rows=[])
    row = payload["replay_rows"][0]
    assert row["no_lookahead_source_time"] == row["candle_time"]
    for key in ("max_pain_context_at_candle", "vix_regime_at_candle", "volatility_state_at_candle", "advanced_context_at_candle"):
        assert key in row
