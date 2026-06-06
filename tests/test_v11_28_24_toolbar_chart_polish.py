from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML


def test_top_toolbar_uses_compact_icon_controls_and_tooltips():
    html = DASHBOARD_HTML
    assert 'role="toolbar"' in html
    assert 'class="topIconBtn primary"' in html
    assert 'data-tip="Export current dashboard report"' in html
    assert 'data-tip="Toggle light / dark theme"' in html
    assert 'toolbarFilters' in html
    assert 'Export</button>' not in html
    assert 'id="themeBtn"' in html


def test_chart_js_has_titles_axis_labels_legends_and_empty_state():
    html = DASHBOARD_HTML
    assert 'plugins:{title:{display:true,text:meta.title},legend:{display:true,position:\'bottom\'}' in html
    assert 'x:{title:{display:true,text:meta.x}' in html
    assert 'y:{beginAtZero:true,title:{display:true,text:meta.y}' in html
    assert 'No chart data available' in html
    assert 'Y-axis: Price' in html
    assert 'X-axis: Candle time/index' in html
