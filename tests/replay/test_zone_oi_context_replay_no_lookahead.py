from optionedge_ai.realtime_dashboard.zone_oi_flow_intelligence import build_zone_oi_flow_intelligence


def test_replay_patch2_fields_have_candle_source_time():
    candles=[{"symbol":"NIFTY","timestamp":f"09:{15+i:02d}","open":100+i,"high":101+i,"low":99+i,"close":100.5+i,"volume":1000+i*100,"vwap":100,"cpr_top":100.2,"cpr_bottom":99.8,"orb_high":101,"orb_low":99,"poc":100,"vah":101,"val":99} for i in range(8)]
    payload=build_zone_oi_flow_intelligence(selected_symbol="NIFTY", candle_rows=candles, option_rows=[])
    assert payload["replay_rows"]
    row=payload["replay_rows"][-1]
    assert row["no_lookahead_source_time"] == row["candle_time"]
    assert "intraday_context_at_candle" in row
    assert "volume_order_flow_at_candle" in row
    assert "trap_state_at_candle" in row
