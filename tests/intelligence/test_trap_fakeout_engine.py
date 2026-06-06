from optionedge_ai.intelligence.traps import TrapFakeoutEngine


def stop_hunt_candles():
    rows=[]
    for i in range(8):
        rows.append({"open":100+i*0.1,"high":101,"low":99.5,"close":100.2,"volume":1000})
    rows.append({"open":100.5,"high":102.0,"low":100.2,"close":100.4,"volume":2500})
    return rows


def test_stop_hunt_fakeout_detected():
    r = TrapFakeoutEngine().evaluate(
        candles=stop_hunt_candles(),
        intraday={"opening_range_status":"OR_BREAKOUT","vwap_state":"VWAP_RECLAIM","cpr_breakout_status":"CPR_BREAKOUT"},
        order_flow={"volume_expansion_status":"LOW_VOLUME_BREAKOUT_WARNING","breakout_volume_quality":"WEAK","volume_climax_status":"NO_VOLUME_CLIMAX"},
        oi_flow={"covering_only_warning":"NO"},
    )
    assert r.stop_hunt_status == "STOP_HUNT_ABOVE_SWING_HIGH"
    assert r.fake_breakout_status == "FAKE_BREAKOUT_RISK"
    assert r.trap_decision_impact in {"WAIT", "BLOCK"}


def test_covering_only_chase_risk():
    r = TrapFakeoutEngine().evaluate(candles=stop_hunt_candles()[:6], intraday={}, order_flow={}, oi_flow={"covering_only_warning":"YES"})
    assert r.covering_chase_risk == "COVERING_ONLY_CHASE_RISK"
