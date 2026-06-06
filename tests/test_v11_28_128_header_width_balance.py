from pathlib import Path

HTML = Path('optionedge_ai/realtime_dashboard/html_page.py').read_text(encoding='utf-8')


def test_v128_width_tuning_marker_and_scope_present():
    assert 'v11_28_128 header proportional width tuning' in HTML
    assert '.oe-topbar-v101 #instrument' in HTML
    assert '.oe-topbar-v101 #mode' in HTML
    assert '.oe-command-chip.spot-chip' in HTML


def test_v128_symbol_and_mode_dropdown_widths_are_not_tiny():
    # User reported Symbol/Mode controls became too narrow after secondary chips moved out.
    assert 'width:132px!important' in HTML
    assert 'min-width:132px!important' in HTML
    assert 'width:92px!important' in HTML
    assert 'min-width:92px!important' in HTML
    # Narrow desktop still remains usable instead of previous ~78px squeezed controls.
    assert 'width:116px!important' in HTML
    assert 'width:82px!important' in HTML


def test_v128_spot_ticker_is_bounded_not_overexpanded():
    # Spot remains primary, but should not take all newly available center space.
    assert 'grid-template-columns:252px 82px 82px!important' in HTML
    assert 'width:252px!important' in HTML
    assert 'max-width:252px!important' in HTML
    assert 'grid-template-columns:214px 68px 68px!important' in HTML
    assert 'max-width:214px!important' in HTML


def test_v128_secondary_split_still_preserved():
    primary_start = HTML.index('id="oeHeaderStatus"')
    primary_end = HTML.index('</div></div><div class="topRight"', primary_start)
    primary = HTML[primary_start:primary_end]
    for forbidden in ['oeHeadRegimeChip','oeHeadDataTruthChip','oeHeadBrokerTruthChip','oeHeadAuthModeChip','oeHeadScanStatusChip','oeHeadKiteStatusChip']:
        assert forbidden not in primary
    tray = HTML[HTML.index('id="oeHeaderOverflowTray"'):HTML.index('<div id="oeUserMenu"')]
    for required in ['oeTrayRegimeChip','oeTrayModeChip','oeTrayDataTruthChip','oeTrayBrokerTruthChip','oeTrayAuthModeChip','oeTrayScanStatusChip','oeTrayKiteStatusChip']:
        assert required in tray
