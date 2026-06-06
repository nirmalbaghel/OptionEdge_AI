from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "optionedge_ai" / "realtime_dashboard" / "html_page.py").read_text(encoding="utf-8")


def test_render_function_restored_and_used_by_refresh_theme_and_search():
    assert "function render(){try{showError(null);" in HTML
    assert "['globalHeader',()=>updateGlobalHeaderStatus()]" in HTML
    assert "['institutionalPages',()=>renderInstitutionalPages()]" in HTML
    assert "['zoneOiVisibilityPages',()=>renderZoneOiVisibilityPages()]" in HTML
    assert "async function refreshAll()" in HTML
    assert "await oeLoadSessionIdentity();render();" in HTML
    assert "qNode.addEventListener('input',render)" in HTML


def test_v123_single_row_header_override_supersedes_two_row_media_contract():
    assert "v11_28_123 final shell root-cause fixes" in HTML
    assert "grid-template-areas:none!important" in HTML
    assert "min-height:48px!important;height:48px!important" in HTML
    assert "display:grid!important;grid-template-columns:minmax(176px,220px) minmax(0,1fr)" in HTML
    assert "repeat(7,minmax(46px,.38fr))" in HTML
    assert "min-height:86px" in HTML  # older v121 block retained but overridden by later v123 CSS


def test_spot_ticker_waiting_state_is_explicit_and_not_stuck_on_dash_only():
    assert "function oeTickerValue" in HTML
    assert "function oeIsMissingTickerValue" in HTML
    assert "priceText=oeIsMissingTickerValue(price)?'Waiting':fmt(price)" in HTML
    assert "t.source==='WAITING_FOR_LIVE_SCAN'?'Run scan':'—'" in HTML
    assert "waiting for published market ticker truth" in HTML
    assert "const rawSpot=oeTickerValue(ticker" in HTML


def test_user_avatar_menu_has_close_auto_hide_and_escape_behavior():
    assert "id=\"oeUserMenuClose\"" in HTML
    assert "class=\"oe-user-menu-close\"" in HTML
    assert "function oeCloseUserMenu()" in HTML
    assert "function oeToggleUserMenu(ev)" in HTML
    assert "oeUserMenuClose_v123" in HTML
    assert "document.addEventListener('click'" in HTML
    assert "if(ev.key==='Escape')oeCloseUserMenu()" in HTML
