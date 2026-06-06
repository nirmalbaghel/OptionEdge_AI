from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML_PAGE = (ROOT / "optionedge_ai" / "realtime_dashboard" / "html_page.py").read_text(encoding="utf-8")
CONFIG = (ROOT / "config" / "app_config.yaml").read_text(encoding="utf-8")


def test_execution_siren_controls_are_present_and_browser_unlock_is_required():
    assert "Execution Siren Alerts" in HTML_PAGE
    assert "Enable Sound Alerts" in HTML_PAGE
    assert "Browser sound is locked" in HTML_PAGE
    assert "enableSoundAlerts()" in HTML_PAGE
    assert "testSiren()" in HTML_PAGE
    assert "snoozeSiren()" in HTML_PAGE


def test_siren_is_global_and_not_selected_symbol_scoped():
    scan_start = HTML_PAGE.index("function scanDashboardPopups")
    scan_end = HTML_PAGE.index("function keyOf", scan_start)
    scan_code = HTML_PAGE[scan_start:scan_end]
    assert "currentSymbol" not in scan_code
    assert "rowsForSymbol" not in scan_code
    assert "selectedSymbol" not in scan_code
    assert "recent_executions" in scan_code
    assert "open_positions" in scan_code
    assert "position_lifecycle" in scan_code


def test_only_execution_and_critical_events_are_loud_siren_events():
    assert "const SIREN_EVENT_CODES" in HTML_PAGE
    for code in [
        "ORDER_EXECUTED",
        "TRADE_ENTERED",
        "TRADE_EXITED",
        "SL_HIT",
        "TARGET_HIT",
        "LIVE_ORDER_REJECTED",
        "BROKER_DESYNC_FATAL",
        "KILL_SWITCH_TRIGGERED",
        "PROTECTION_MISSING",
        "POSITION_MISMATCH",
    ]:
        assert code in HTML_PAGE
    # Trade watch / no trade states should exist as silent configuration, not loud siren triggers.
    loud_block = HTML_PAGE[HTML_PAGE.index("const SIREN_EVENT_CODES"):HTML_PAGE.index("let sirenAudioCtx")]
    assert "NO_TRADE" not in loud_block
    assert "TRADE_WATCH" not in loud_block
    assert "WAIT_FOR_MTF_ALIGNMENT" not in loud_block


def test_repeat_acknowledge_snooze_and_mode_controls_exist():
    for marker in [
        "Repeat Until Acknowledged",
        "Siren for LIVE Mode",
        "Siren for PAPER Mode",
        "Volume",
        "Snooze",
        "startRepeatingSiren",
        "stopRepeatingSiren",
        "modeAllowedForSound",
        "shouldSound",
    ]:
        assert marker in HTML_PAGE


def test_config_declares_global_selected_symbol_independent_siren_policy_without_duplicates():
    assert CONFIG.count("execution_siren_alerts:") == 1
    assert "scope: GLOBAL_EVENT_STREAM" in CONFIG
    assert "selected_symbol_independent: true" in CONFIG
    assert "browser_unlock_required: true" in CONFIG
    assert "ORDER_EXECUTED" in CONFIG
    assert "TRADE_WATCH" in CONFIG
    assert "WAIT_FOR_EV_POSITIVE" in CONFIG
