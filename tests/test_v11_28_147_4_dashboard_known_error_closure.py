from optionedge_ai.realtime_dashboard.dashboard_known_error_closure import build_known_error_closure_summary
from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML


def test_known_error_summary_contract():
    summary = build_known_error_closure_summary({"candle_data_status": "NO_CANDLE_DATA", "old_generic_message_replaced": True})
    assert summary["failed_to_fetch"]["blank_screen_allowed"] is False
    assert summary["min_arg_empty_sequence"]["dashboard_endpoint_error_allowed"] is False
    assert summary["live_chart_cockpit_candle_error"]["old_generic_message_replaced"] is True


def test_frontend_fetch_failure_and_retry_diagnostics_present():
    assert "Dashboard API unavailable" in DASHBOARD_HTML or "Failed to fetch" in DASHBOARD_HTML
    assert "Retry" in DASHBOARD_HTML or "retry" in DASHBOARD_HTML
    assert "invalid JSON" in DASHBOARD_HTML or "Invalid JSON" in DASHBOARD_HTML or "JSON" in DASHBOARD_HTML
