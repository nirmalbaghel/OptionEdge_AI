from pathlib import Path

HTML = Path('optionedge_ai/realtime_dashboard/html_page.py').read_text(encoding='utf-8')


def test_sidebar_accordion_final_css_overrides_block_display():
    assert 'v11.28.111 final sidebar accordion enforcement' in HTML
    assert '.nav.accordionNav .navSection > .navItems{display:none!important;}' in HTML
    assert '.nav.accordionNav .navSection.open > .navItems{display:block!important;}' in HTML


def test_collapsed_sidebar_preserves_flyout_only_on_hover_or_click():
    assert '.app.sidebarCollapsed .nav.accordionNav .navSection > .navItems{display:none!important;}' in HTML
    assert '.app.sidebarCollapsed .nav.accordionNav .navSection:hover > .navItems' in HTML
    assert '.app.sidebarCollapsed .nav.accordionNav .navSection.flyoutOpen > .navItems{display:block!important;}' in HTML


def test_group_click_toggles_open_and_aria_expanded():
    assert "const wasOpen=sec.classList.contains('open')" in HTML
    assert "sec.classList.add('open')" in HTML
    assert "g.setAttribute('aria-expanded','false')" in HTML
    assert "btn.setAttribute('aria-expanded','true')" in HTML


def test_nav_item_closes_collapsed_flyout_after_selection():
    assert "showPage(b.dataset.page)" in HTML
    assert "classList.contains('sidebarCollapsed')" in HTML
    assert "x.classList.remove('flyoutOpen')" in HTML
