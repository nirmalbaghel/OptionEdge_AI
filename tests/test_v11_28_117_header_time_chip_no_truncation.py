from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML


def test_time_chip_uses_time_only_not_date_plus_time():
    assert "const clockText=now.toLocaleTimeString" in DASHBOARD_HTML
    assert "const clockText=now.toLocaleDateString" not in DASHBOARD_HTML
    assert 'id="oeHeadClock">—</em>' in DASHBOARD_HTML


def test_refresh_and_time_chips_have_enough_width_at_1366():
    assert ".oe-command-chip.refresh-chip{min-width:92px" in DASHBOARD_HTML
    assert ".oe-command-chip.time-chip{min-width:92px" in DASHBOARD_HTML
    assert "minmax(88px,.58fr) minmax(88px,.58fr)" in DASHBOARD_HTML
    assert "font-variant-numeric:tabular-nums!important" in DASHBOARD_HTML


def test_1366_media_does_not_shrink_clock_below_time_capacity():
    assert "@media(max-width:1366px){.oe-command-chip.refresh-chip{min-width:88px" in DASHBOARD_HTML
    assert ".oe-command-chip.time-chip{min-width:88px" in DASHBOARD_HTML
    assert "flex-basis:92px" in DASHBOARD_HTML
