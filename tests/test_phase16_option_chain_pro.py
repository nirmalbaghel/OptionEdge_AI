from __future__ import annotations

from optionedge_ai.realtime_dashboard.option_chain_pro import (
    OptionChainProBuilder,
    build_option_chain_pro,
    classify_tradeability,
)
from optionedge_ai.realtime_dashboard.page_api import get_dashboard_page_api_definition, build_page_payload_envelope
from optionedge_ai.realtime_dashboard.page_registry import get_page_definition, render_dashboard_page
from optionedge_ai.realtime_dashboard.page_renderers.option_chain_pro_page import render_option_chain_pro_page
from optionedge_ai.realtime_dashboard.unified_cockpit import DRILLDOWN_LINKS
from optionedge_ai.realtime_dashboard.data_service import RealtimeDashboardDataService


def _row(**overrides):
    row = {
        "symbol": "NIFTY",
        "expiry": "2026-06-04",
        "strike": 25000,
        "underlying_ltp": 25010,
        "freshness_status": "FRESH",
        "data_truth_status": "SAFE",
        "ce_ltp": 100,
        "ce_bid": 99,
        "ce_ask": 100,
        "ce_bid_qty": 100,
        "ce_ask_qty": 100,
        "ce_volume": 1000,
        "ce_oi": 10000,
        "ce_oi_change": 100,
        "ce_iv": 12.5,
        "ce_delta": 0.52,
        "ce_gamma": 0.01,
        "ce_theta": -2.1,
        "ce_vega": 4.2,
        "pe_ltp": 90,
        "pe_bid": 89,
        "pe_ask": 90,
        "pe_bid_qty": 100,
        "pe_ask_qty": 100,
        "pe_volume": 1100,
        "pe_oi": 12000,
        "pe_oi_change": -50,
        "pe_iv": 13.1,
        "pe_delta": -0.48,
        "pe_gamma": 0.011,
        "pe_theta": -1.9,
        "pe_vega": 4.0,
    }
    row.update(overrides)
    return row


def test_option_chain_data_contract_builds_from_published_rows():
    contract = build_option_chain_pro(selected_symbol="NIFTY", option_chain_rows=[_row(), _row(strike=25100, ce_oi=20000)])
    data = contract.to_dict()
    assert data["selected_symbol"] == "NIFTY"
    assert data["selected_expiry"] == "2026-06-04"
    assert data["available_expiries"] == ["2026-06-04"]
    assert data["summary"]["row_count"] == 2
    assert data["pcr"] is not None
    assert data["source_contract"]["broker_kite_call"] is False
    assert data["source_contract"]["order_api_call"] is False


def test_ce_pe_row_normalization_and_atm_marker():
    data = build_option_chain_pro(selected_symbol="NIFTY", option_chain_rows=[_row(strike=24900), _row(strike=25000), _row(strike=25100)]).to_dict()
    atm_rows = [r for r in data["rows"] if r["atm_marker"] == "ATM"]
    assert len(atm_rows) == 1
    assert atm_rows[0]["strike"] == 25000
    assert atm_rows[0]["ce_bid"] == 99
    assert atm_rows[0]["pe_ask"] == 90


def test_tradeability_classifications():
    assert classify_tradeability(ce_bid=99, ce_ask=100, ce_bid_qty=100, ce_ask_qty=100, ce_volume=1000, pe_bid=89, pe_ask=90, pe_bid_qty=100, pe_ask_qty=100, pe_volume=1000, ce_spread_pct=1, pe_spread_pct=1)[0] == "TRADEABLE"
    assert classify_tradeability(ce_bid=1, ce_ask=2, ce_bid_qty=100, ce_ask_qty=100, ce_volume=1000, pe_bid=1, pe_ask=2, pe_bid_qty=100, pe_ask_qty=100, pe_volume=1000, ce_spread_pct=66, pe_spread_pct=66)[0] == "WIDE_SPREAD"
    assert classify_tradeability(ce_bid=99, ce_ask=100, ce_bid_qty=0, ce_ask_qty=100, ce_volume=1000, pe_bid=89, pe_ask=90, pe_bid_qty=100, pe_ask_qty=100, pe_volume=1000, ce_spread_pct=1, pe_spread_pct=1)[0] == "LOW_DEPTH"
    assert classify_tradeability(ce_bid=99, ce_ask=100, ce_bid_qty=100, ce_ask_qty=100, ce_volume=1000, pe_bid=89, pe_ask=90, pe_bid_qty=100, pe_ask_qty=100, pe_volume=1000, ce_spread_pct=1, pe_spread_pct=1, freshness_status="STALE")[0] == "STALE_QUOTE"
    assert classify_tradeability(ce_bid=None, ce_ask=100, ce_bid_qty=100, ce_ask_qty=100, ce_volume=1000, pe_bid=89, pe_ask=90, pe_bid_qty=100, pe_ask_qty=100, pe_volume=1000, ce_spread_pct=None, pe_spread_pct=1)[0] == "MISSING_BID_ASK"
    assert classify_tradeability(ce_bid=99, ce_ask=100, ce_bid_qty=100, ce_ask_qty=100, ce_volume=1000, pe_bid=89, pe_ask=90, pe_bid_qty=100, pe_ask_qty=100, pe_volume=1000, ce_spread_pct=1, pe_spread_pct=1, row_data_status="PARTIAL_DATA")[0] == "PARTIAL_DATA"


def test_empty_state_renders_without_fake_rows():
    data = build_option_chain_pro(selected_symbol="NIFTY", option_chain_rows=[]).to_dict()
    assert data["empty_state"]["is_empty"] is True
    assert data["empty_state"]["fake_rows"] is False
    html = render_option_chain_pro_page(data)
    assert "No fake option-chain rows" in html
    assert "No published option-chain rows" in html


def test_option_chain_page_registered_and_renders_truth_banner():
    page = get_page_definition("optionchainpro")
    assert page is not None
    assert page.data_contract_key == "option_chain_pro"
    assert page.supports_selected_symbol is True
    html = render_dashboard_page("optionchainpro", build_option_chain_pro(selected_symbol="NIFTY", option_chain_rows=[_row()]).to_dict())
    assert "optionChainProTruthBanner" in html
    assert "CE / PE Ladder" in html
    assert "broker_kite_call" in html


def test_page_api_registry_includes_optionchainpro_and_envelope_works():
    definition = get_dashboard_page_api_definition("optionchainpro")
    assert definition is not None
    assert definition.api_path == "/api/dashboard/page/optionchainpro"
    assert definition.data_contract_key == "option_chain_pro"
    payload = build_option_chain_pro(selected_symbol="NIFTY", option_chain_rows=[_row()]).to_dict()
    envelope = build_page_payload_envelope(page_id="optionchainpro", payload=payload, selected_symbol="NIFTY", mode="PAPER", start="2026-06-04", end="2026-06-04", requested_limit=999999)
    assert envelope["status"] == "OK"
    assert envelope["page_id"] == "optionchainpro"
    assert envelope["row_limit"]["clamped"] is True
    assert envelope["safety_contract"]["broker_kite_call"] is False


def test_data_service_option_chain_payload_projects_without_external_calls(monkeypatch):
    service = RealtimeDashboardDataService(dashboard_config={"benchmark": {"enabled": False}})
    contract = build_option_chain_pro(selected_symbol="NIFTY", option_chain_rows=[_row()]).to_dict()
    monkeypatch.setattr(service, "dashboard_payload", lambda start, end, mode, instrument: {"dashboard_pages": {"option_chain_pro": contract}})
    payload = service.option_chain_pro_payload("2026-06-04", "2026-06-04", "PAPER", "NIFTY")
    assert payload["status"] == "OK"
    assert payload["broker_kite_call"] is False
    assert payload["telegram_api_call"] is False
    assert payload["order_api_call"] is False
    assert payload["decision_recompute_from_dashboard"] is False
    assert payload["payload"]["summary"]["row_count"] == 1
    page_payload = service.dashboard_page_payload("optionchainpro", "2026-06-04", "2026-06-04", "PAPER", "NIFTY", limit=10)
    assert page_payload["page_id"] == "optionchainpro"
    assert page_payload["data_contract_key"] == "option_chain_pro"


def test_phase12_cockpit_drilldown_includes_option_chain_pro():
    links = {page_id: title for title, page_id, _ in DRILLDOWN_LINKS}
    assert links["optionchainpro"] == "Option Chain Pro"


def test_old_options_intelligence_page_ids_still_exist_in_dashboard_html():
    from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML
    assert "Option Chain Pro" in DASHBOARD_HTML
    assert "OI/Greeks" in DASHBOARD_HTML or "Greeks" in DASHBOARD_HTML
    assert "Strike Insights" in DASHBOARD_HTML or "strike" in DASHBOARD_HTML.lower()


def test_no_forbidden_runtime_imports_in_option_chain_modules():
    import pathlib
    files = [
        pathlib.Path("optionedge_ai/realtime_dashboard/option_chain_pro.py"),
        pathlib.Path("optionedge_ai/realtime_dashboard/page_renderers/option_chain_pro_page.py"),
    ]
    forbidden = ["KiteConnect", "KiteTicker", "place_order", "DecisionPipeline", "telegram.Bot", "requests.post"]
    for path in files:
        text = path.read_text()
        for token in forbidden:
            assert token not in text
