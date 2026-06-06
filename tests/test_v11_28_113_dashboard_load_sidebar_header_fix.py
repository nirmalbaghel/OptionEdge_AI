from pathlib import Path
import re

HTML = Path('optionedge_ai/realtime_dashboard/html_page.py').read_text(encoding='utf-8')


def test_no_direct_nullable_dom_value_access_remains():
    assert "$('q').value" not in HTML
    assert "$('instrument').value" not in HTML
    assert "$('mode').value" not in HTML
    assert "$('start').value" not in HTML
    assert "$('end').value" not in HTML
    assert 'const domValue=' in HTML
    assert 'const setDomValue=' in HTML


def test_dashboard_load_uses_safe_value_setters_for_optional_controls():
    assert "setDomValue('start',today)" in HTML
    assert "setDomValue('end',today)" in HTML
    assert "setDomValue('backtestDate',today)" in HTML
    assert "setDomValue('dateBacktestDate',today)" in HTML
    assert "setDomValue('optionReplayDate',today)" in HTML


def test_collapsed_flyout_restores_item_icons_and_text():
    assert 'v11.28.113 dashboard load + sidebar/header visual recovery' in HTML
    assert '.app.sidebarCollapsed .nav.accordionNav .navItems .navItemText{display:inline-block!important' in HTML
    assert '.app.sidebarCollapsed .nav.accordionNav .navItems .navItemIcon{width:16px!important' in HTML
    assert '.app.sidebarCollapsed .nav.accordionNav .navItems{min-width:252px!important' in HTML


def test_expanded_sidebar_group_text_cannot_wrap_vertically():
    assert '.nav.accordionNav .navGroupLabel{display:flex!important' in HTML
    assert 'white-space:nowrap!important;overflow-wrap:normal!important;word-break:normal!important' in HTML
    assert '.nav.accordionNav .navGroupText{display:inline-block!important' in HTML
    assert 'text-overflow:ellipsis!important;white-space:nowrap!important' in HTML


def test_header_filters_hide_wrapping_label_text_at_laptop_width():
    assert '.oe-topbar-v101 .oe-header-label{font-size:0!important' in HTML
    assert '.oe-topbar-v101 .toolbarFilters.oe-compact-filters{min-width:236px!important' in HTML
    assert '@media(max-width:1366px)' in HTML


def test_v11_28_113_browser_load_has_no_null_value_error_and_flyout_text_visible():
    import json
    import pytest
    pytest.importorskip('playwright.sync_api')
    from playwright.sync_api import sync_playwright
    from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML

    summary = {'dashboard_pages': {}, 'tables': {}, 'alerts': [], 'selected_market_ticker': {}, 'mode': 'PAPER'}
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path='/usr/bin/chromium')
        page = browser.new_page(viewport={'width': 1366, 'height': 900})
        errors = []
        page.on('pageerror', lambda exc: errors.append(str(exc)))
        page.route('**/api/summary*', lambda route: route.fulfill(status=200, content_type='application/json', body=json.dumps(summary)))
        page.route('**/api/**', lambda route: route.fulfill(status=200, content_type='application/json', body='{}'))
        page.set_content(DASHBOARD_HTML, wait_until='domcontentloaded')
        page.wait_for_timeout(700)
        assert not any('reading \'value\'' in e or 'Cannot read properties of null' in e for e in errors)
        # A relative fetch can fail under set_content without a base URL; this check is specifically for the user-visible null.value crash.

        # collapsed rail flyout should expose item text, not icon-only blank rows
        page.evaluate("document.getElementById('appShell').classList.add('sidebarCollapsed')")
        first = page.locator('.navSection').first
        first.hover()
        page.wait_for_timeout(200)
        texts = page.locator('.navSection').first.locator('.navItemText') if False else None
        visible_texts = page.evaluate("""
          [...document.querySelectorAll('.navSection:first-of-type .navItemText')]
            .filter(x=>getComputedStyle(x).display!=='none' && x.offsetWidth>0)
            .map(x=>x.textContent.trim())
        """)
        assert any('Dashboard Home' in x or 'Trading War Room' in x for x in visible_texts)
        browser.close()
