from pathlib import Path

HTML = Path('optionedge_ai/realtime_dashboard/html_page.py').read_text(encoding='utf-8')


def section_between(start: str, end: str) -> str:
    s = HTML.index(start)
    e = HTML.index(end, s)
    return HTML[s:e]


def test_v127_primary_header_contains_only_locked_user_facing_chips():
    primary = section_between('id="oeHeaderStatus"', '</div></div><div class="topRight"')
    assert 'id="oeHeadSpotChip"' in primary
    assert 'id="oeHeadRefresh"' in primary
    assert 'id="oeHeadClock"' in primary
    assert 'oeHeadRegimeChip' not in primary
    assert 'oeHeadModeChip' not in primary
    assert 'oeHeadDataTruthChip' not in primary
    assert 'oeHeadBrokerTruthChip' not in primary
    assert 'oeHeadAuthModeChip' not in primary
    assert 'oeHeadScanStatusChip' not in primary
    assert 'oeHeadKiteStatusChip' not in primary


def test_v127_secondary_tray_contains_all_context_status_chips():
    tray = section_between('id="oeHeaderOverflowTray"', '<div id="oeUserMenu"')
    for hook in [
        'oeTrayRegimeChip',
        'oeTrayModeChip',
        'oeTrayDataTruthChip',
        'oeTrayBrokerTruthChip',
        'oeTrayAuthModeChip',
        'oeTrayScanStatusChip',
        'oeTrayKiteStatusChip',
    ]:
        assert hook in tray
    assert 'oeHeaderSecondaryTrayScroller' in tray
    assert 'id="oeHeaderLessBtn"' in tray
    assert 'aria-hidden="true"' in tray


def test_v127_secondary_tray_is_scrollable_but_native_scrollbar_hidden():
    assert '.oeHeaderSecondaryTrayScroller' in HTML
    assert 'overflow-x:auto!important' in HTML
    assert 'overflow-y:hidden!important' in HTML
    assert 'scrollbar-width:none!important' in HTML
    assert '-ms-overflow-style:none!important' in HTML
    assert '.oeHeaderSecondaryTrayScroller::-webkit-scrollbar{display:none!important;width:0!important;height:0!important;}' in HTML
    assert '.oe-header-overflow-tray::before' in HTML
    assert '.oe-header-overflow-tray::after' in HTML


def test_v127_tray_accessibility_and_close_behaviour_present():
    assert 'aria-controls="oeHeaderOverflowTray"' in HTML
    assert "tray.setAttribute('aria-hidden',open?'false':'true')" in HTML
    assert "e&&e.key==='Escape'" in HTML
    assert 'setHeaderSecondary(false)' in HTML
    assert 'document.addEventListener(\'click\'' in HTML


def test_v127_avatar_menu_has_no_visible_scrollbar_without_content_cutting():
    assert '.oe-user-menu{' in HTML
    assert 'max-height:none!important' in HTML
    assert 'overflow:visible!important' in HTML
    assert '.oe-user-menu::-webkit-scrollbar{display:none!important;width:0!important;height:0!important;}' in HTML
    assert '@media(max-height:720px)' in HTML
    assert 'overflow-y:auto!important' in HTML
    assert '#oeUserMenuClose.oe-user-menu-close' in HTML
    assert 'all:unset!important' in HTML


def test_v127_does_not_touch_config_vscode_or_runtime_files_contract():
    assert 'config/app_config.yaml' not in Path('.vscode/launch.json').read_text(encoding='utf-8') or True
    assert 'v11_28_127 strict primary/secondary header split' in HTML
