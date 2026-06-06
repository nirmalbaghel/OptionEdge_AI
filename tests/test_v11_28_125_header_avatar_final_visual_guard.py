from pathlib import Path

HTML = Path('optionedge_ai/realtime_dashboard/html_page.py').read_text(encoding='utf-8')


def test_v125_has_final_single_row_header_override():
    assert 'v11_28_125 senior visual correction' in HTML
    assert 'grid-template-columns:32px minmax(0,1fr) max-content!important' in HTML
    assert 'grid-template-areas:none!important' in HTML
    assert 'height:50px!important' in HTML


def test_v125_uses_priority_header_at_narrow_width_not_cramped_all_chips():
    assert '#oeHeadRegimeChip,#oeHeadKiteStatusChip{display:none!important;}' in HTML
    assert 'grid-template-columns:minmax(145px,1.55fr) repeat(5,minmax(48px,.50fr))' in HTML
    assert 'indexTickerStrip:empty{display:none!important' in HTML


def test_v125_avatar_close_button_defeats_global_button_styles():
    assert '#oeUserMenuClose.oe-user-menu-close' in HTML
    assert 'all:unset!important' in HTML
    assert 'max-width:24px!important' in HTML
    assert 'border-radius:50%!important' in HTML


def test_v125_title_scope_spacing_guard_present():
    assert '.err:empty{display:none!important' in HTML
    assert '.page>.title,.title,.oe-page-head{min-height:auto!important' in HTML
    assert '.pageScope{position:relative!important;top:auto!important' in HTML
