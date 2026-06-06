from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML


def test_sidebar_has_single_professional_scroll_region():
    html = DASHBOARD_HTML
    assert "v11.28.114 Sidebar Professional Scroll" in html
    assert ".side{height:100vh!important;overflow:hidden!important;display:flex!important;flex-direction:column!important" in html
    assert ".nav.accordionNav{flex:1 1 auto!important;min-height:0!important;max-height:none!important;overflow-y:auto!important;overflow-x:hidden!important" in html
    assert ".nav.accordionNav::-webkit-scrollbar{width:0!important;height:0!important;display:none!important" in html


def test_sidebar_group_headers_are_uniform_one_line():
    html = DASHBOARD_HTML
    assert "--oe-sidebar-group-height:34px" in html
    assert "height:var(--oe-sidebar-group-height)!important" in html
    assert "white-space:nowrap!important" in html
    assert "text-overflow:ellipsis!important" in html
    assert ".navGroupText{display:block!important;min-width:0!important;overflow:hidden!important;text-overflow:ellipsis!important;white-space:nowrap!important" in html


def test_compact_group_labels_preserve_full_titles_for_tooltips():
    html = DASHBOARD_HTML
    assert "const compactGroupLabels" in html
    assert "'DATA TRUTH & BROKER TRUTH':'DATA TRUTH'" in html
    assert "'SCANNER & STRATEGY WORKFLOW':'SCANNER'" in html
    assert "'TRADES & EXECUTION':'TRADES'" in html
    assert "data-title=\"${escapeAttr(g)}\"" in html
    assert "${escapeHtml(displayGroup)}" in html


def test_collapsed_sidebar_flyout_preserved():
    html = DASHBOARD_HTML
    assert ".app.sidebarCollapsed .side{width:58px!important;overflow:visible!important" in html
    assert ".app.sidebarCollapsed .nav.accordionNav{overflow:visible!important" in html
    assert ".app.sidebarCollapsed .navItems{left:52px!important" in html
