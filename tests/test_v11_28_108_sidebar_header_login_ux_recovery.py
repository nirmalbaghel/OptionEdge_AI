from __future__ import annotations

import re
from pathlib import Path

from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML


def test_v11_28_108_top_header_has_single_brand_and_icon_actions() -> None:
    top = DASHBOARD_HTML.split('<div class="top oe-topbar-v101"', 1)[1].split('<div id="indexTickerStrip"', 1)[0]
    assert 'oe-top-brand' not in top
    assert 'aria-label="Refresh dashboard" title="Refresh dashboard">↻</button>' in top
    assert 'aria-label="Export current dashboard report" title="Export current dashboard report">⇩</button>' in top
    assert 'aria-label="Toggle dark or light theme" title="Toggle theme">◐</button>' in top
    assert 'aria-label="Execution siren settings" title="Siren settings">⚙</button>' in top
    assert 'Refresh</button>' not in top
    assert 'Report</button>' not in top
    assert 'Theme</button>' not in top
    assert 'Siren</button>' not in top
    assert 'oe-user-chip' in top
    assert 'oe-user-caret' in top


def test_v11_28_108_sidebar_search_and_icons_exist_for_all_groups_and_items() -> None:
    assert 'id="sidebarMenuSearch"' in DASHBOARD_HTML
    assert 'sidebarSearchBox' in DASHBOARD_HTML
    assert 'function setupSidebarMenuSearch()' in DASHBOARD_HTML
    assert 'navGroupIcon' in DASHBOARD_HTML
    assert 'navItemIcon' in DASHBOARD_HTML
    assert 'sidebarNoResults' in DASHBOARD_HTML
    assert 'data-keywords=' in DASHBOARD_HTML


def test_v11_28_108_collapsed_sidebar_has_professional_icon_flyout() -> None:
    required = [
        '.app.sidebarCollapsed .navGroupIcon',
        '.app.sidebarCollapsed .navItems',
        '.app.sidebarCollapsed .navItems::before',
        '.app.sidebarCollapsed .navSection:hover .navItems',
        '.app.sidebarCollapsed .brand img',
    ]
    for token in required:
        assert token in DASHBOARD_HTML


def test_v11_28_108_auto_refresh_is_real_toggle_not_static_label() -> None:
    assert 'id="autoRefreshToggle"' in DASHBOARD_HTML
    assert 'oe_auto_refresh_timer_v108' in DASHBOARD_HTML
    assert 'setInterval(()=>{if(document.visibilityState!==\'hidden\')refreshAll();},30000)' in DASHBOARD_HTML
    assert "ar.addEventListener('change',resetAutoRefreshTimer)" in DASHBOARD_HTML


def test_v11_28_108_theme_toggle_has_real_light_mode_and_persistence() -> None:
    assert 'html[data-theme=light]' in DASHBOARD_HTML
    assert "localStorage.setItem('oe_theme',next)" in DASHBOARD_HTML
    assert "localStorage.getItem('oe_theme')" in DASHBOARD_HTML


def test_v11_28_108_sidebar_routes_still_cover_every_rendered_page() -> None:
    pages = set(re.findall(r'id="page-([^"]+)"', DASHBOARD_HTML))
    block = DASHBOARD_HTML.split('const groups=[', 1)[1].split('];', 1)[0]
    targets = set(re.findall(r"\['([^']+)'\s*,\s*'[^']+'", block))
    assert len(pages) >= 60
    assert pages == targets


def test_v11_28_108_login_required_page_routes_render_login_page_not_raw_json() -> None:
    server = Path('optionedge_ai/realtime_dashboard/server.py').read_text(encoding='utf-8')
    assert 'def _login_required_response' in server
    assert 'def _is_api_route' in server
    assert 'render_login_page(' in server
    assert 'if self._is_api_route(path):' in server
    assert 'self._login_required_response(parsed.path)' in server
    initial_guard = server.split('def do_GET', 1)[1].split('if parsed.path in {"/", "/dashboard"}', 1)[0]
    assert 'self._json({"status": "LOGIN_REQUIRED"' not in initial_guard
