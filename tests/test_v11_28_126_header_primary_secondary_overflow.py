from pathlib import Path

HTML = Path('optionedge_ai/realtime_dashboard/html_page.py').read_text(encoding='utf-8')


def test_v126_has_professional_header_more_less_controls():
    assert 'v11_28_126 professional header overflow' in HTML
    assert 'id="oeHeaderMoreBtn"' in HTML
    assert 'toggleHeaderSecondary()' in HTML
    assert 'id="oeHeaderLessBtn"' in HTML
    assert 'setHeaderSecondary(false)' in HTML


def test_v126_secondary_tray_contains_secondary_context_chips():
    assert 'id="oeHeaderOverflowTray"' in HTML
    assert 'Secondary Context' in HTML
    assert 'id="oeTrayRegimeChip"' in HTML
    assert 'id="oeTrayKiteStatusChip"' in HTML
    assert 'id="oeTrayAuthModeChip"' in HTML
    assert 'id="oeTrayScanStatusChip"' in HTML
    assert 'overflow-x:auto' in HTML


def test_v126_narrow_width_keeps_primary_header_and_moves_secondary_to_tray():
    assert '@media(max-width:1500px)' in HTML
    assert '#oeHeadRegimeChip,#oeHeadKiteStatusChip{display:none!important;}' in HTML
    assert 'body.oe-header-secondary-open .oe-header-overflow-tray{display:flex!important;}' in HTML


def test_v126_secondary_tray_values_are_refreshed_with_header():
    assert "set('oeTrayRegime',regime)" in HTML
    assert "set('oeTrayKiteStatus',kiteStatus)" in HTML
    assert "set('oeTrayAuthMode',authMode)" in HTML
    assert "set('oeTrayScanStatus',scanStatus)" in HTML
    assert "oeSetTooltip('oeTrayRegimeChip'" in HTML
