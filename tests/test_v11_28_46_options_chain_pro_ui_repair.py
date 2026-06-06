from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML


def test_options_chain_pro_uses_isolated_visual_theme():
    assert "v11.28.47 isolated Option Chain Pro desk-grade shell" in DASHBOARD_HTML
    assert 'body[data-page="optionchainpro"] .content' in DASHBOARD_HTML
    assert 'options_intelligence_theme' not in DASHBOARD_HTML  # implementation detail is not rendered
    assert 'class="optionSummaryNotice"' in DASHBOARD_HTML


def test_options_chain_pro_has_responsive_shell_and_intel_panel():
    assert 'grid-template-columns:minmax(0,1fr) minmax(360px,430px)' in DASHBOARD_HTML
    assert 'optionChainLeft' in DASHBOARD_HTML
    assert 'position:sticky;top:84px' in DASHBOARD_HTML
    assert 'No fake/dummy option-chain rows are added' in DASHBOARD_HTML
    assert 'data_quality_notes' in DASHBOARD_HTML


def test_show_page_sets_body_page_scope_for_css_isolation():
    assert "document.body.setAttribute('data-page',p)" in DASHBOARD_HTML
