from optionedge_ai.intelligence.context import IntradayContextEngine


def rows(price=101.0, vwap=100.0, top=100.5, bottom=100.0, oh=100.8, ol=99.7, gap="GAP_UP", poc=100.2, vah=100.9, val=99.6):
    return [
        {"timestamp":"09:15","open":99.8,"high":100.2,"low":99.5,"close":99.9,"volume":1000,"vwap":99.95,"cpr_top":top,"cpr_bottom":bottom,"pivot":100.2,"orb_high":oh,"orb_low":ol,"gap_type":gap,"poc":poc,"vah":vah,"val":val},
        {"timestamp":"09:20","open":100.0,"high":price+0.2,"low":99.8,"close":price,"volume":1500,"vwap":vwap,"cpr_top":top,"cpr_bottom":bottom,"pivot":100.2,"r1":101.5,"s1":99.2,"orb_high":oh,"orb_low":ol,"gap_type":gap,"poc":poc,"vah":vah,"val":val},
    ]


def test_intraday_context_breakout_trend_candidate():
    r = IntradayContextEngine().evaluate(rows(), current_price=101.2)
    assert r.status == "OK"
    assert r.cpr_width_type in {"NARROW_CPR", "NORMAL_CPR", "WIDE_CPR"}
    assert r.cpr_breakout_status == "CPR_BREAKOUT"
    assert r.vwap_state in {"VWAP_RECLAIM", "VWAP_ACCEPTANCE_ABOVE"}
    assert r.opening_range_status == "OR_BREAKOUT"
    assert r.market_profile_state == "VALUE_AREA_BREAKOUT_ACCEPTANCE"
    assert r.day_type == "TREND_DAY_CANDIDATE"
    assert r.intraday_context_decision_impact == "BOOST_BULLISH"


def test_intraday_context_missing_is_insufficient():
    r = IntradayContextEngine().evaluate([], current_price=100.0)
    assert r.status == "INSUFFICIENT_DATA"
    assert r.intraday_context_data_quality == "INSUFFICIENT"
    assert "fabricated" in " ".join(r.explanation)
