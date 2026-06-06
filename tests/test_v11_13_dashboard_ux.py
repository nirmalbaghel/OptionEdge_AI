from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML


def test_v11_13_dashboard_pages_present():
    assert "Command Center" in DASHBOARD_HTML
    assert "Live Chart Cockpit" in DASHBOARD_HTML
    assert "Daily Review" in DASHBOARD_HTML
    assert "Intelligence Lab" in DASHBOARD_HTML
    assert "Logs / DB" in DASHBOARD_HTML
    assert "One page = one purpose" in DASHBOARD_HTML


def test_v11_13_dashboard_simplified_navigation():
    assert 'data-page="command"' in DASHBOARD_HTML
    assert 'data-page="chart"' in DASHBOARD_HTML
    assert 'data-page="risk"' in DASHBOARD_HTML
    assert 'id="page-command"' in DASHBOARD_HTML
    assert 'id="page-chart"' in DASHBOARD_HTML
