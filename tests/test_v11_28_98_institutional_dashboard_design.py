from __future__ import annotations

import re

from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML
from optionedge_ai.realtime_dashboard.page_registry import get_page_definition, render_dashboard_page


def _page_ids() -> set[str]:
    return set(re.findall(r'id="page-([^"]+)"', DASHBOARD_HTML))


def test_v11_28_98_institutional_pages_are_registered_and_rendered():
    ids = _page_ids()
    assert "tradingwarroom" in ids
    assert "backtestautopsy" in ids
    assert get_page_definition("tradingwarroom") is not None
    assert get_page_definition("backtestautopsy") is not None
    assert 'id="page-tradingwarroom"' in render_dashboard_page("tradingwarroom")
    assert 'id="page-backtestautopsy"' in render_dashboard_page("backtestautopsy")


def test_v11_28_98_sidebar_targets_have_matching_pages():
    ids = _page_ids()
    block = DASHBOARD_HTML.split('const groups=[', 1)[1].split('];', 1)[0]
    nav_targets = set(re.findall(r"\['([^']+)'\s*,\s*'[^']+'", block))
    required = {"tradingwarroom", "backtestautopsy", "decisiontruth", "optionchainpro", "userrights"}
    assert required.issubset(nav_targets)
    missing = {target for target in nav_targets if target not in ids}
    assert not missing


def test_v11_28_98_dark_terminal_design_tokens_present():
    assert '<html lang="en" data-theme="dark">' in DASHBOARD_HTML
    assert "Institutional Terminal Design System" in DASHBOARD_HTML
    assert "--oe-bg:#050a12" in DASHBOARD_HTML
    assert "sidebarMenuSearch" in DASHBOARD_HTML
    assert "Read-only dashboard · No live orders from UI" in DASHBOARD_HTML


def test_v11_28_98_no_fake_runtime_market_values_in_new_pages():
    html = render_dashboard_page("tradingwarroom") + render_dashboard_page("backtestautopsy")
    forbidden = ["532.61", "24752", "312", "$1,200", "Alex Carter", "SPY"]
    for token in forbidden:
        assert token not in html
    assert "Awaiting" in html or "awaiting" in html
