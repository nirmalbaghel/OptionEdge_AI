from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _html_source() -> str:
    return (ROOT / "optionedge_ai" / "realtime_dashboard" / "html_page.py").read_text(encoding="utf-8")


def test_sidebar_navigation_has_modern_loading_cursor_contract():
    source = _html_source()

    assert "body.oe-page-loading,body.oe-page-loading *{cursor:progress!important}" in source
    assert ".navItem.oePageItemLoading" in source
    assert "@keyframes oeSpin" in source
    assert "aria-busy" in source


def test_sidebar_page_switch_tracks_data_load_until_settled():
    source = _html_source()

    assert "function oeSetPageLoading(on,pageId)" in source
    assert "function oeTrackPageLoading(pageId,promise)" in source
    assert "function oeLoadActivePageWithCursor(pageId,tasks)" in source
    assert "Promise.allSettled(tasks)" in source
    assert "oeLoadActivePageWithCursor(activePage,loadTasks)" in source
    assert "loadTasks.push(oeLoadPageData(activePage,true).then(()=>render()))" in source


def test_auto_refresh_does_not_force_cursor_flicker_by_default():
    source = _html_source()

    assert "async function refreshAll(showBusy=false)" in source
