from __future__ import annotations

import re

from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML


def _page_ids() -> set[str]:
    return set(re.findall(r'id="page-([^"]+)"', DASHBOARD_HTML))


def _sidebar_targets() -> set[str]:
    block = DASHBOARD_HTML.split('const groups=[', 1)[1].split('];', 1)[0]
    return set(re.findall(r"\['([^']+)'\s*,\s*'[^']+'", block))


def test_v11_28_99_every_rendered_page_has_sidebar_route():
    page_ids = _page_ids()
    targets = _sidebar_targets()
    assert len(page_ids) >= 60
    assert page_ids == targets


def test_v11_28_99_full_dashboard_institutional_design_tokens_present():
    required_tokens = [
        '--oe-bg:#050b14',
        '--oe-sidebar:#06101d',
        '--oe-header:#050c16',
        '--oe-card:#0c1828',
        '--oe-green:#43d463',
        '--oe-amber:#f5c542',
        '--oe-red:#ff5252',
        'Full Dashboard Institutional Redesign Pass',
        'All 60+ pages under institutional terminal visual system',
    ]
    for token in required_tokens:
        assert token in DASHBOARD_HTML


def test_v11_28_99_required_sidebar_groups_exist():
    required_groups = [
        'COMMAND',
        'MARKET & DATA',
        'DECISION & RISK',
        'TRADES & EXECUTION',
        'BACKTEST & REPLAY',
        'DATA TRUTH & BROKER TRUTH',
        'SCANNER & STRATEGY WORKFLOW',
        'ALERTS & NOTIFICATIONS',
        'REPORTS & EXPORTS',
        'ADMIN & SETTINGS',
        'SYSTEM & DIAGNOSTICS',
    ]
    for group in required_groups:
        assert group in DASHBOARD_HTML


def test_v11_28_99_key_reference_pages_are_present():
    ids = _page_ids()
    required = {
        'tradingwarroom',
        'backtestautopsy',
        'decisiontruth',
        'userrights',
        'command',
        'optionchainpro',
        'datebacktest',
        'backtestpro',
        'risk',
        'capital',
        'reports',
    }
    assert required.issubset(ids)


def test_v11_28_99_dashboard_search_is_ui_only():
    search_block = DASHBOARD_HTML.split('function setupSidebarMenuSearch()', 1)[1].split('rebuildInstitutionalSidebar();', 1)[0]
    forbidden = ['fetch(', 'XMLHttpRequest', '/api/', 'refreshAll()', 'showPage(']
    for token in forbidden:
        assert token not in search_block
