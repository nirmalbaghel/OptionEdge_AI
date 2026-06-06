from optionedge_ai.realtime_dashboard.zone_oi_flow_intelligence import build_zone_oi_flow_intelligence


def test_zone_oi_dashboard_required_fields_and_selected_symbol_filtering():
    payload = build_zone_oi_flow_intelligence(selected_symbol='NIFTY', candle_rows=[{'timestamp':'09:15','instrument':'BANKNIFTY','open':1,'high':2,'low':1,'close':1.5},{'timestamp':'09:15','instrument':'NIFTY','open':100,'high':101,'low':99,'close':100}], option_rows=[])
    s = payload['summary'][0]
    for k in ['nearest_demand_zone','nearest_supply_zone','price_location','zone_state','zone_strength','zone_freshness','retest_count','zone_flip_status','zone_target','zone_invalidation','zone_rr','zone_decision_impact','buildup_state','options_flow_state','call_writing_strength','put_writing_strength','call_unwinding_status','put_unwinding_status','call_short_covering','put_short_covering','oi_wall_shift','covering_only_warning','expiry_adjustment_risk','oi_signal_conflict','oi_data_quality','zone_oi_agreement','trap_risk','entry_quality','target_quality']:
        assert k in s
    assert payload['safety_contract']['fake_data_generation'] is False
    assert payload['selected_symbol'] == 'NIFTY'
