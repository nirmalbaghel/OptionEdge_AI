from optionedge_ai.realtime_dashboard.data_service import RealtimeDashboardDataService
from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML
from optionedge_ai.realtime_dashboard.page_registry import get_registered_dashboard_pages


def make_service(tmp_path):
    return RealtimeDashboardDataService(
        db_url=f"sqlite:///{tmp_path/'empty.db'}",
        csv_base_path=str(tmp_path / "logs"),
        dashboard_config={"payload_cache_ttl_seconds": 0},
    )


def test_page_health_inventory_covers_registry_and_live_chart(tmp_path):
    service = make_service(tmp_path)
    payload = service.dashboard_payload("2026-06-03", "2026-06-03", "PAPER", "NIFTY")
    page_health = payload["page_health"]
    registry_count = len(get_registered_dashboard_pages())
    assert page_health["total_pages"] >= registry_count
    ids = {row["page_id"] for row in page_health["per_page"]}
    assert "chart" in ids
    assert "tradingwarroom" in ids
    assert page_health["pages_broken"] == 0


def test_summary_contains_all_pages_and_ui_ux_contract(tmp_path):
    service = make_service(tmp_path)
    payload = service.dashboard_payload("2026-06-03", "2026-06-03", "PAPER", "NIFTY")
    assert payload["all_pages_binding_summary"]["blank_screen_allowed"] is False
    assert payload["ui_ux_preservation_summary"]["dark_theme_status"] == "PRESERVED"
    assert payload["dark_theme_preservation_summary"]["table_grid_readability_preserved"] is True
    assert payload["known_error_closure_summary"]["live_chart_cockpit_candle_error"]["fake_ohlc_generated"] is False


def test_render_health_all_page_fields(tmp_path):
    service = make_service(tmp_path)
    health = service.dashboard_render_health_payload("2026-06-03", "2026-06-03", "PAPER", "NIFTY")
    assert health["global_render_risk"] in {"LOW", "HIGH"}
    assert health["dark_theme_risk"] == "LOW"
    assert health["summary_read_only_status"] == "READ_ONLY_BY_CONTRACT"
    assert health["empty_chart_array_safety_status"] == "SAFE_DIAGNOSTIC_CARD"


def test_dark_theme_and_live_chart_stacked_cards_preserved():
    assert ".oe-live-cockpit-stack" in DASHBOARD_HTML
    assert "grid-template-columns:1fr" in DASHBOARD_HTML
    assert "liveChartDiagnosticPanel" in DASHBOARD_HTML
    assert "tableWrap" in DASHBOARD_HTML
    assert "position:sticky" in DASHBOARD_HTML
    assert "overflow-x:auto" in DASHBOARD_HTML


def test_optional_dashboard_sections_are_null_safe():
    assert "tableOrEmpty('backtestProReports'" in DASHBOARD_HTML
    assert 'id="backtestProReports"' not in DASHBOARD_HTML
    assert "function tableOrEmpty(id,rows,fields,title,meta,action){let el=$(id);if(!el)return;" in DASHBOARD_HTML
    assert "function renderHero(id,title,subtitle,facts,sideTitle,sideText){let el=$(id);if(!el)return;" in DASHBOARD_HTML
