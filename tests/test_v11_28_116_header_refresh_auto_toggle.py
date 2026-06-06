from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML


def test_refresh_chip_has_full_time_capacity_and_tooltip():
    assert 'class="oe-command-chip refresh-chip"' in DASHBOARD_HTML
    assert 'id="oeHeadRefresh">--:--:--</em>' in DASHBOARD_HTML
    assert 'Last dashboard refresh:' in DASHBOARD_HTML
    assert '.oe-command-chip.refresh-chip' in DASHBOARD_HTML
    assert 'text-overflow:clip' in DASHBOARD_HTML


def test_auto_refresh_toggle_has_visible_state_and_timer_control():
    assert 'id="autoRefreshControl"' in DASHBOARD_HTML
    assert 'id="autoRefreshState">ON</strong>' in DASHBOARD_HTML
    assert 'function updateAutoRefreshVisualState()' in DASHBOARD_HTML
    assert "state.textContent=on?'ON':'OFF'" in DASHBOARD_HTML
    assert "clearInterval(oe_auto_refresh_timer_v108)" in DASHBOARD_HTML
    assert "setInterval(()=>{if(document.visibilityState!=='hidden')refreshAll();},30000)" in DASHBOARD_HTML


def test_auto_refresh_off_class_and_title_are_present():
    assert '.oe-auto-refresh.icon-toggle.off' in DASHBOARD_HTML
    assert 'Auto refresh OFF: manual refresh only' in DASHBOARD_HTML
    assert 'Auto refresh ON: dashboard refreshes every 30 seconds' in DASHBOARD_HTML
