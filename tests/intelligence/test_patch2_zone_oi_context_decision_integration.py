from optionedge_ai.intelligence.zone_oi_flow_intelligence import ZoneOIFlowIntelligenceEngine


def test_zone_oi_engine_exposes_patch2_metrics_on_missing_data():
    check = ZoneOIFlowIntelligenceEngine({}).evaluate(instrument="NIFTY", market={"spot_price":100.0})
    assert "intraday_context" in check.metrics
    assert "volume_order_flow" in check.metrics
    assert "trap_fakeout" in check.metrics
    assert check.metrics["broker_kite_call"] is False
    assert check.action in {"WATCH", "ALLOW"}


def test_old_config_compatibility_for_patch2_defaults():
    eng = ZoneOIFlowIntelligenceEngine({"zone_oi_flow":{"zone":{"min_zone_rr":1.2}}})
    check = eng.evaluate(instrument="BANKNIFTY", market={"spot_price":100.0})
    assert check.name == "zone_oi_flow_intelligence"
