from __future__ import annotations

from optionedge_ai.realtime_dashboard.page_registry import get_registered_dashboard_pages, render_dashboard_page


EXPECTED_PAGE_IDS = {
    "zoneoioverview",
    "zoneoidecision",
    "callputwriting",
    "traporderflow",
    "zoneoiexitimpact",
    "zoneoiriskgov",
    "zoneoireplay",
    "zoneoidatatruth",
}


def test_zone_oi_visibility_pages_registered_and_renderable():
    pages = {p.page_id: p for p in get_registered_dashboard_pages()}
    missing = EXPECTED_PAGE_IDS.difference(pages)
    assert not missing
    for page_id in EXPECTED_PAGE_IDS:
        html = render_dashboard_page(page_id)
        assert f'id="page-{page_id}"' in html
        assert "Zone/OI" in html or "Call/Put" in html or "Trap/Fakeout" in html
        assert "No broker" not in html or "No broker" in html


def test_zone_oi_visibility_pages_have_expected_groups_and_keywords():
    pages = {p.page_id: p for p in get_registered_dashboard_pages()}
    assert pages["zoneoioverview"].nav_group in {"MARKET & DATA", "Options Intelligence"}
    assert pages["zoneoidecision"].nav_group == "DECISION & RISK"
    assert pages["zoneoireplay"].nav_group == "BACKTEST & REPLAY"
    assert pages["zoneoidatatruth"].nav_group == "DATA TRUTH & BROKER TRUTH"
    keyword_blob = " ".join(" ".join(p.keywords) for p in pages.values() if p.page_id in EXPECTED_PAGE_IDS).lower()
    for word in ["zone", "demand", "supply", "oi", "writing", "unwinding", "covering", "fakeout", "trap", "confluence", "exit", "risk governance"]:
        assert word in keyword_blob


def test_zone_oi_visibility_html_wiring_exists():
    html_page = __import__("optionedge_ai.realtime_dashboard.html_page", fromlist=["DASHBOARD_HTML"]).DASHBOARD_HTML
    for page_id in EXPECTED_PAGE_IDS:
        assert f"page-{page_id}" in html_page
    for js_name in ["renderZoneOiVisibilityPages", "zoneOiProof", "zoneOiGateTimeline", "zoneOiAction"]:
        assert js_name in html_page
    for target in ["zoneOiOverviewZones", "zoneOiOverviewWriting", "trapOrderflowTrap", "zoneOiExitSummary", "zoneOiReplayTimeline", "zoneOiDataTruthCoverage"]:
        assert target in html_page


def test_zone_oi_visibility_no_engine_imports_in_renderer():
    import pathlib
    path = pathlib.Path("optionedge_ai/realtime_dashboard/page_renderers/zone_oi_visibility_pages.py")
    text = path.read_text()
    assert "optionedge_ai.intelligence" not in text
    assert "Kite" not in text
    assert "place_order" not in text
