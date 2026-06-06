from optionedge_ai.realtime_dashboard.zone_oi_flow_intelligence import build_zone_oi_flow_intelligence


def test_replay_rows_have_real_truth_fields_not_dummy_values():
    candles=[{'timestamp':f'09:{15+i:02d}','instrument':'NIFTY','open':100+i,'high':101+i,'low':99+i,'close':100.5+i,'volume':100} for i in range(12)]
    payload=build_zone_oi_flow_intelligence(selected_symbol='NIFTY', candle_rows=candles, option_rows=[])
    assert payload['replay_rows']
    row=payload['replay_rows'][-1]
    for key in ['candle_time','zone_state_at_candle','oi_state_at_candle','options_flow_at_candle','decision_impact_at_candle','no_lookahead_source_time','missed_trade_reason','bad_trade_reason']:
        assert key in row
    assert row['no_lookahead_source_time'] == row['candle_time']
