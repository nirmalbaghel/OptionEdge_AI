from optionedge_ai.realtime_dashboard.zone_oi_flow_intelligence import build_zone_oi_flow_intelligence


def test_dashboard_patch2_fields_and_symbol_filtering():
    candles=[
        {"symbol":"NIFTY","timestamp":"09:15","open":100,"high":101,"low":99,"close":100.5,"volume":1000,"vwap":100,"cpr_top":100.2,"cpr_bottom":99.8,"pivot":100,"r1":101,"s1":99,"orb_high":100.8,"orb_low":99.5,"poc":100,"vah":100.9,"val":99.4},
        {"symbol":"NIFTY","timestamp":"09:20","open":100.5,"high":102,"low":100.4,"close":101.5,"volume":2500,"vwap":100.2,"cpr_top":100.2,"cpr_bottom":99.8,"pivot":100,"r1":102,"s1":99,"orb_high":100.8,"orb_low":99.5,"poc":100,"vah":100.9,"val":99.4},
        {"symbol":"BANKNIFTY","timestamp":"09:20","open":200,"high":201,"low":199,"close":200.5,"volume":1000},
    ]
    payload=build_zone_oi_flow_intelligence(selected_symbol="NIFTY", candle_rows=candles, option_rows=[], context_rows=[])
    s=payload["summary"][0]
    for k in ["cpr_state","vwap_state","opening_range_status","volume_expansion_status","trap_type","trap_decision_impact"]:
        assert k in s
    assert payload["selected_symbol"] == "NIFTY"
    assert all((r.get("symbol") in (None,"", "NIFTY")) for r in payload["zone_rows"])
    assert payload["safety_contract"]["broker_kite_call"] is False
