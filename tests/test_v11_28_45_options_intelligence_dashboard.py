from optionedge_ai.options_intelligence import OptionChainIntelligenceBuilder
from optionedge_ai.realtime_dashboard.data_service import RealtimeDashboardDataService
from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML


def test_options_intelligence_builder_uses_dynamic_leg_data_only():
    builder = OptionChainIntelligenceBuilder()
    payload = builder.build(
        instrument="BANKNIFTY",
        data={},
        decisions=[],
        candidates=[],
        predictions=[{"instrument":"BANKNIFTY","timestamp":"2026-05-26T10:00:00","market_move_bias":"BULLISH","spot":55105}],
        volatility_rows=[{"instrument":"BANKNIFTY","timestamp":"2026-05-26T10:00:00","atm_iv":66.7,"iv_percentile":100}],
        data_truth_legs=[],
        strike_rows=[{
            "instrument":"BANKNIFTY",
            "expiry":"2026-05-26",
            "logged_at":"2026-05-26T10:00:00",
            "legs": '[{"instrument":"BANKNIFTY","expiry":"2026-05-26","strike":55100,"option_type":"CE","price":10,"delta":0.5,"gamma":0.001,"theta":-2,"vega":4,"tradingsymbol":"BANKNIFTY26MAY55100CE"},{"instrument":"BANKNIFTY","expiry":"2026-05-26","strike":55100,"option_type":"PE","price":12,"delta":-0.5,"gamma":0.001,"theta":-2,"vega":4,"tradingsymbol":"BANKNIFTY26MAY55100PE"}]'
        }],
        trade_legs=[],
    )
    assert payload["summary"][0]["instrument"] == "BANKNIFTY"
    assert payload["summary"][0]["data_source"] == "NONE"
    assert payload["summary"][0]["data_status"] == "NO_CHAIN_DATA"
    assert payload["summary"][0]["decision_use"] == "OBSERVE_ONLY_PENDING_VALIDATION"
    assert payload["chain"] == []


def test_realtime_dashboard_payload_exposes_options_intelligence_pages():
    svc = RealtimeDashboardDataService(db_url="sqlite:///data/optionedge_ai.db", csv_base_path="data/logs", dashboard_config={}, settings=None)
    payload = svc.dashboard_payload("2026-05-26", "2026-05-26", "ALL", "BANKNIFTY")
    pages = payload["dashboard_pages"]
    assert "options_intelligence" in pages
    assert "option_chain_intelligence" in payload["tables"]
    assert pages["options_intelligence"]["summary"][0]["paper_live_scope"].startswith("Same dashboard intelligence")


def test_dashboard_html_has_grouped_options_intelligence_pages():
    assert 'data-title="Options Intelligence"' in DASHBOARD_HTML
    assert 'id="page-optionchainpro"' in DASHBOARD_HTML
    assert 'id="page-optionmarketmood"' in DASHBOARD_HTML
    assert 'id="page-strikeinsights"' in DASHBOARD_HTML
    assert "renderOptionsIntelligencePage" in DASHBOARD_HTML
