from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML


def test_zone_oi_flow_dashboard_renders_acceptance_uat_and_field_contract_rows():
    assert "p.acceptance_rows" in DASHBOARD_HTML
    assert "p.uat_readiness_rows" in DASHBOARD_HTML
    assert "p.field_contract_rows" in DASHBOARD_HTML
    assert "uat_ready_status" in DASHBOARD_HTML
    assert "selected_symbol_filter_status" in DASHBOARD_HTML
