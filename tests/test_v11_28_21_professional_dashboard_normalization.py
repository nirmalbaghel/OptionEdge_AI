from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML


def test_diagnostic_tables_render_as_professional_cards_with_debug_view():
    assert "professionalCardIds" in DASHBOARD_HTML
    assert "professionalRows" in DASHBOARD_HTML
    assert "Advanced Debug View" in DASHBOARD_HTML
    assert "proRecord" in DASHBOARD_HTML
    assert "proPairs" in DASHBOARD_HTML


def test_raw_scanner_heading_removed_from_user_facing_dashboard():
    assert "Raw Scanner Events" not in DASHBOARD_HTML
    assert "Advanced Scanner Diagnostics" in DASHBOARD_HTML


def test_professional_empty_state_and_scope_remain_available():
    assert "emptyState" in DASHBOARD_HTML
    assert "pageScope" in DASHBOARD_HTML
    assert "selectedSymbolLabel" in DASHBOARD_HTML
