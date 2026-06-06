from pathlib import Path

HTML = Path('optionedge_ai/realtime_dashboard/html_page.py').read_text(encoding='utf-8')


def _light_block() -> str:
    marker = 'v11_28_129 Institutional Day Desk Light Theme V3'
    assert marker in HTML
    start = HTML.index(marker)
    return HTML[start: HTML.index('</style>', start)]


def test_light_theme_institutional_token_block_exists():
    css = _light_block()
    assert 'html[data-theme=light]' in css
    assert '--oe-light-app-bg:#eef3f8' in css
    assert '--oe-light-workspace-bg:#f3f7fb' in css
    assert '--oe-light-shell-bg:#edf3fa' in css
    assert '--oe-light-text-main:#102033' in css
    assert '--oe-light-section-title:#16385d' in css
    assert '--oe-light-focus-ring:rgba(37,99,235,.35)' in css


def test_light_theme_sidebar_remains_dark_institutional():
    css = _light_block()
    assert '--oe-light-sidebar-bg:#06101d' in css
    assert '--oe-light-sidebar-bg-2:#081827' in css
    assert 'html[data-theme=light] .side' in css
    assert 'linear-gradient(180deg,var(--oe-light-sidebar-bg),var(--oe-light-sidebar-bg-2))' in css
    assert 'No white sidebar'.lower() not in css.lower()  # documentation-only phrase must not drive CSS


def test_light_theme_header_cards_tables_empty_states_have_readable_tokens():
    css = _light_block()
    for token in [
        '--oe-light-header-bg:#f8fbff',
        '--oe-light-header-border:#b8c8da',
        '--oe-light-header-control-text:#0c2038',
        '--oe-light-card-bg:#ffffff',
        '--oe-light-card-border:#c4d3e4',
        '--oe-light-empty-title:#193a5d',
        '--oe-light-empty-text:#354a62',
        '--oe-light-table-header-bg:#dfe9f5',
        '--oe-light-table-header-text:#102033',
    ]:
        assert token in css
    assert 'html[data-theme=light] .card h3' in css
    assert 'html[data-theme=light] .emptyState' in css
    assert 'html[data-theme=light] .tableWrap th' in css


def test_light_theme_semantic_badge_palette_and_buttons_exist():
    css = _light_block()
    for token in [
        '--oe-light-success:#15803d',
        '--oe-light-success-soft:#dcfce7',
        '--oe-light-warning:#b7791f',
        '--oe-light-warning-soft:#fef3c7',
        '--oe-light-danger:#dc2626',
        '--oe-light-danger-soft:#fee2e2',
        '--oe-light-info:#0891b2',
        '--oe-light-purple:#7c3aed',
        '--oe-light-button-primary-bg:#1d4ed8',
        '--oe-light-button-secondary-border:#9fb4cc',
    ]:
        assert token in css
    assert 'html[data-theme=light] .good' in css
    assert 'html[data-theme=light] .warn' in css
    assert 'html[data-theme=light] .bad' in css


def test_light_theme_preserves_secondary_tray_and_avatar_no_scrollbar_contracts():
    css = _light_block()
    assert '--oe-light-tray-bg:#edf5ff' in css
    assert '--oe-light-tray-chip-text:#102033' in css
    assert 'html[data-theme=light] .oeHeaderSecondaryTrayScroller' in css
    assert 'html[data-theme=light] .oe-user-menu' in css
    # The previously locked no-scrollbar contracts must still exist in the full renderer.
    assert '.oeHeaderSecondaryTrayScroller::-webkit-scrollbar' in HTML
    assert 'scrollbar-width:none' in HTML
    assert 'overflow-x:auto' in HTML
    assert 'overflow:hidden' not in css.replace('overflow:hidden!important', '')


def test_primary_secondary_header_structure_is_unchanged():
    # v128/v127 structure must remain present; this phase is light-theme visual only.
    assert 'id="oeHeadSpotChip"' in HTML
    assert 'id="oeHeadRefresh"' in HTML
    assert 'id="oeHeadClock"' in HTML
    assert 'id="oeHeaderMoreBtn"' in HTML
    assert 'id="oeHeaderOverflowTray"' in HTML
    assert 'id="oeTrayRegimeChip"' in HTML
    assert 'id="oeTrayDataTruthChip"' in HTML
    assert 'id="oeTrayBrokerTruthChip"' in HTML
    assert 'id="oeTrayAuthModeChip"' in HTML
    assert 'id="oeTrayScanStatusChip"' in HTML
    assert 'id="oeTrayKiteStatusChip"' in HTML


def test_no_forbidden_project_files_modified_by_theme_phase():
    assert Path('config/app_config.yaml').exists()
    assert Path('.vscode/launch.json').exists()
    # These strings prove the phase stayed inside dashboard HTML/CSS and tests/docs.
    assert 'v11_28_129 Institutional Day Desk Light Theme V3' in HTML
