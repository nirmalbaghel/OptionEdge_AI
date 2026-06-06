from optionedge_ai.realtime_dashboard.zone_oi_flow_intelligence import build_zone_oi_flow_intelligence


def test_dashboard_payload_contains_patch4_fields_and_selected_symbol_filter():
    candles=[{"timestamp":"t1","symbol":"NIFTY","open":100,"high":101,"low":99,"close":100,"volume":1000},{"timestamp":"t2","symbol":"BANKNIFTY","open":200,"high":202,"low":199,"close":201,"volume":1000}]
    options=[{"timestamp":"t1","symbol":"NIFTY","option_type":"CE","strike":22500,"oi":1000,"oi_change":10,"ltp":100,"volume":1000,"underlying_price":100,"max_pain":100,"max_pain_status":"PUBLISHED","max_pain_reliability":80,"india_vix":14,"india_vix_status":"PUBLISHED","vix_source_reliability":85,"atm_iv":15}]
    payload = build_zone_oi_flow_intelligence(selected_symbol="NIFTY", candle_rows=candles, option_rows=options, context_rows=[], decision_rows=[], exit_rows=[])
    s = payload["summary"][0]
    for key in ("max_pain_status","max_pain_value","distance_from_max_pain","max_pain_reliability","writer_defense_zone","expiry_magnet_warning","max_pain_drift","max_pain_decision_impact","max_pain_explanation","india_vix_status","india_vix_value","vix_regime","vix_spike_status","vix_cooldown_status","vix_source_reliability","iv_vs_vix_divergence","vix_decision_impact","vix_explanation","realized_volatility_state","iv_compression_status","volatility_compression_score","breakout_readiness","volatility_expansion_status","fake_breakout_volatility_risk","volatility_decision_impact","volatility_explanation","advanced_context_status","advanced_context_score","advanced_context_decision_impact","advanced_context_why_approved","advanced_context_why_rejected","advanced_context_why_waiting","advanced_context_data_quality"):
        assert key in s
    assert payload["selected_symbol"] == "NIFTY"
    assert payload["safety_contract"]["broker_kite_call"] is False
