from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML


def test_symbol_scope_dashboard_normalization_markers_present():
    assert "v11.28.17 professional symbol-scope dashboard normalization" in DASHBOARD_HTML
    assert "function currentSymbol()" in DASHBOARD_HTML
    assert "function rowsForSymbol" in DASHBOARD_HTML
    assert "approvalGrid" in DASHBOARD_HTML
    assert "ALL / Comparison" in DASHBOARD_HTML


def test_dashboard_does_not_use_third_party_platform_names():
    forbidden = ["third-party-brand-a", "third-party-brand-b", "external-platform-reference"]
    for name in forbidden:
        assert name not in DASHBOARD_HTML
