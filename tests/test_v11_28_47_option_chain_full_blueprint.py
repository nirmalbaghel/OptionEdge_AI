from optionedge_ai.options_intelligence import OptionChainIntelligenceBuilder
from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML


def test_live_option_chain_category_builds_full_ladder_without_dummy_rows():
    rows = []
    for strike in range(55000, 55900, 100):
        rows.append({
            "instrument": "BANKNIFTY", "expiry": "2026-05-27", "strike": strike,
            "call_ltp": 100 + (strike-55000)/100, "put_ltp": 90 + (55900-strike)/100,
            "call_oi": 1000 + strike, "put_oi": 1200 + strike,
            "call_oi_change_pct": 10, "put_oi_change_pct": 12,
            "call_iv": 66, "put_iv": 67,
            "call_delta": 0.5, "put_delta": -0.5,
            "call_theta": -1.2, "put_theta": -1.1,
            "call_vega": 4.0, "put_vega": 4.1,
            "call_gamma": 0.001, "put_gamma": 0.001,
        })
    payload = OptionChainIntelligenceBuilder().build(
        instrument="BANKNIFTY",
        data={"kite_option_chain": rows},
        decisions=[], candidates=[], predictions=[{"instrument":"BANKNIFTY","spot":55480,"timestamp":"2026-05-27T10:00:00"}],
        volatility_rows=[{"instrument":"BANKNIFTY","atm_iv":66,"iv_percentile":90}],
        data_truth_legs=[], strike_rows=[], trade_legs=[])
    assert payload["summary"][0]["data_status"] == "LIVE_FULL"
    assert len(payload["chain"]) == 9
    assert payload["summary"][0]["decision_use"] == "OBSERVE_ONLY_PENDING_VALIDATION"
    assert payload["data_quality"][0]["data_status"] == "LIVE_FULL"


def test_option_chain_css_is_scoped_and_does_not_depend_on_global_cards():
    assert ".oe-chain-layout" in DASHBOARD_HTML
    assert ".oe-chain-intel-panel" in DASHBOARD_HTML
    assert ".table{}" not in DASHBOARD_HTML
    assert ".card{}" not in DASHBOARD_HTML
