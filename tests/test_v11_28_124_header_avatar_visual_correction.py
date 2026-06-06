from pathlib import Path

HTML = Path('optionedge_ai/realtime_dashboard/html_page.py').read_text(encoding='utf-8')


def test_v124_single_row_header_override_present():
    assert 'v11_28_124 visual correction' in HTML
    assert 'grid-template-areas:none!important' in HTML
    assert 'height:46px!important' in HTML
    assert 'min-height:120px!important' not in HTML.split('v11_28_124 visual correction')[-1]


def test_v124_header_compacts_controls_without_overlap():
    block = HTML.split('v11_28_124 visual correction', 1)[1]
    assert '.topCenter{grid-area:auto!important;display:flex!important' in block
    assert '.oe-header-status{grid-area:auto!important;display:grid!important' in block
    assert 'repeat(7,minmax(39px,.42fr))' in block
    assert '.oe-auto-refresh.icon-toggle{height:28px!important' in block
    assert '.oe-user-chip{height:29px!important' in block


def test_v124_scope_spacing_prevents_title_overlap():
    block = HTML.split('v11_28_124 visual correction', 1)[1]
    assert '.pageScope{position:relative!important;top:auto!important' in block
    assert '.content{padding-top:8px!important;}' in block
    assert '.err:empty{display:none!important}' in block


def test_v124_avatar_close_button_is_corner_icon_not_full_width_row():
    block = HTML.split('v11_28_124 visual correction', 1)[1]
    assert '.oe-user-menu .oe-user-menu-close{position:absolute!important' in block
    assert 'border-radius:999px!important' in block
    assert 'width:24px!important' in block
    assert 'height:24px!important' in block
    assert 'min-height:24px!important' in block
    assert 'padding-right:34px!important' in block
