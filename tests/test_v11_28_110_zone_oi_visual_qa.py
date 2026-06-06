from __future__ import annotations

import json

import pytest

from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML


ZONE_PAGE_IDS = [
    "zoneoioverview",
    "zoneoidecision",
    "callputwriting",
    "traporderflow",
    "zoneoiexitimpact",
    "zoneoiriskgov",
    "zoneoireplay",
    "zoneoidatatruth",
]


def test_v11_28_110_sidebar_search_is_page_scoped_not_group_dump():
    """The menu search should not show every item in a group just because one item matches."""
    assert "const groupTitle=" in DASHBOARD_HTML
    assert "groupMatch || blob.includes(q)" in DASHBOARD_HTML
    assert "String(sec.dataset.search||'').includes(q)" not in DASHBOARD_HTML
    assert "Escape" in DASHBOARD_HTML and "Enter" in DASHBOARD_HTML


def test_v11_28_110_zone_pages_have_browser_visual_qa_overrides():
    assert "v11_28_110 browser-level Zone/OI visual QA fixes" in DASHBOARD_HTML
    assert ".oe-zone-vis-page .zoneOiEvidenceGrid" in DASHBOARD_HTML
    assert "@media(max-width:1366px)" in DASHBOARD_HTML
    assert "OptionEdge_AI v11.28.111" in DASHBOARD_HTML


@pytest.mark.parametrize("page_id", ZONE_PAGE_IDS)
def test_v11_28_110_zone_pages_are_rendered_once(page_id: str):
    assert DASHBOARD_HTML.count(f'id="page-{page_id}"') == 1


def test_v11_28_110_no_dashboard_engine_side_effect_markers():
    forbidden = ["place_order(", "KiteConnect(", "kite.place_order", "send_telegram("]
    for marker in forbidden:
        assert marker not in DASHBOARD_HTML


def test_v11_28_110_browser_level_search_and_width_smoke():
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright

    summary = {"dashboard_pages": {}, "tables": {}, "alerts": [], "selected_market_ticker": {}, "mode": "PAPER"}
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path="/usr/bin/chromium")
        page = browser.new_page(viewport={"width": 1366, "height": 900})
        page.route("**/api/summary*", lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps(summary)))
        page.route("**/api/**", lambda route: route.fulfill(status=200, content_type="application/json", body="{}"))
        page.set_content(DASHBOARD_HTML, wait_until="domcontentloaded")
        page.wait_for_timeout(500)

        assert page.locator("#sidebarMenuSearch").count() == 1
        page.fill("#sidebarMenuSearch", "writing")
        page.wait_for_timeout(100)
        visible = page.evaluate("[...document.querySelectorAll('.navItem')].filter(x=>getComputedStyle(x).display!=='none').map(x=>x.textContent.trim())")
        assert any("Writing" in item for item in visible)
        assert len(visible) < 10

        for width in [1366, 1600, 1920]:
            page.set_viewport_size({"width": width, "height": 900})
            page.wait_for_timeout(100)
            for page_id in ["zoneoioverview", "zoneoidecision", "callputwriting", "traporderflow", "zoneoireplay", "optionchainpro", "decisiontruth", "backtestpro"]:
                page.evaluate(f"showPage('{page_id}')")
                page.wait_for_timeout(30)
                doc_width = page.evaluate("document.documentElement.scrollWidth")
                client_width = page.evaluate("document.documentElement.clientWidth")
                assert doc_width <= client_width + 2
        browser.close()
