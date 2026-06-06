from __future__ import annotations

from optionedge_ai.realtime_dashboard.alert_center import (
    NotificationPolicyClassifier,
    build_alert_center,
    SIREN_EVENT_TYPES,
)
from optionedge_ai.realtime_dashboard.page_registry import get_page_definition, render_dashboard_page
from optionedge_ai.realtime_dashboard.page_api import get_dashboard_page_api_definition, build_page_payload_envelope
from optionedge_ai.realtime_dashboard.unified_cockpit import DRILLDOWN_LINKS
from optionedge_ai.realtime_dashboard.execution_truth import build_execution_truth
from optionedge_ai.realtime_dashboard.trade_review_journal import build_trade_review_journal


def test_alert_center_data_contract_builds_from_published_rows():
    contract = build_alert_center(
        selected_symbol="NIFTY",
        mode="PAPER",
        alert_rows=[
            {"alert_id": "a1", "symbol": "NIFTY", "event_type": "ORDER_EXECUTED", "severity": "CRITICAL", "message": "order executed"},
            {"alert_id": "a2", "symbol": "NIFTY", "event_type": "NO_TRADE", "severity": "INFO", "message": "no trade"},
        ],
    ).to_dict()
    assert contract["summary"]["total_alerts"] == 2
    assert contract["summary"]["siren_eligible_count"] == 1
    assert contract["safety_contract"]["telegram_send_from_dashboard"] is False


def test_siren_eligibility_true_for_required_events():
    classifier = NotificationPolicyClassifier()
    for event in SIREN_EVENT_TYPES:
        row = classifier.classify({"event_type": event, "severity": "CRITICAL", "message": event})
        assert row["siren_eligible"] is True, event
        assert row["repeat_until_ack"] is True
        assert row["sound_profile"] == "CRITICAL_PULSE_ALARM_MP3"


def test_siren_eligibility_false_for_watch_wait_and_startup_diagnostics():
    classifier = NotificationPolicyClassifier()
    for event in ["NO_TRADE", "TRADE_WATCH", "WAIT_FOR_MTF_ALIGNMENT", "WAIT_FOR_EV_POSITIVE", "WAIT_FOR_POP_REPAIR", "WAIT_FOR_PRICE_IMPROVEMENT"]:
        row = classifier.classify({"event_type": event, "severity": "INFO", "message": event})
        assert row["siren_eligible"] is False
    startup = classifier.classify({"event_type": "ORDER_EXECUTED", "severity": "WARNING", "purpose": "startup_route_verification", "message": "Telegram route is active"})
    assert startup["siren_eligible"] is False
    assert startup["telegram_eligible"] is False
    assert startup["suppressed_low_value"] is True


def test_telegram_policy_meaningful_events_and_suppressed_routine():
    classifier = NotificationPolicyClassifier()
    assert classifier.classify({"event_type": "TRADE_EXITED", "severity": "INFO", "message": "trade exited"})["telegram_eligible"] is True
    assert classifier.classify({"event_type": "KILL_SWITCH_TRIGGERED", "severity": "CRITICAL", "message": "kill switch"})["telegram_eligible"] is True
    assert classifier.classify({"event_type": "HEARTBEAT", "severity": "INFO", "message": "routine heartbeat"})["telegram_eligible"] is False
    assert classifier.classify({"event_type": "STARTUP_ROUTE_VERIFICATION", "severity": "WARNING", "message": "startup route verification"})["telegram_eligible"] is False


def test_chart_attachment_and_suppressed_low_value_classification():
    classifier = NotificationPolicyClassifier()
    chart = classifier.classify({"event_type": "CHART_PATTERN_FORMING", "severity": "INFO", "message": "chart pattern forming"})
    assert chart["chart_attachment_eligible"] is True
    suppressed = classifier.classify({"event_type": "DIAGNOSTIC_PING", "severity": "DEBUG", "message": "routine diagnostic ping"})
    assert suppressed["suppressed_low_value"] is True
    assert suppressed["suppression_reason"] == "ROUTINE_OR_LOW_VALUE_DIAGNOSTIC"


def test_alert_center_page_registered_and_renders_sections():
    page = get_page_definition("alertcenter")
    assert page is not None
    assert page.data_contract_key == "alert_center"
    html = render_dashboard_page("alertcenter", build_alert_center(alert_rows=[{"event_type": "SL_HIT", "severity": "CRITICAL", "message": "SL hit"}]).to_dict())
    assert "alertCenterPage" in html
    assert "Siren Eligible Alerts" in html
    assert "Telegram Eligible Alerts" in html
    assert "Suppressed Low-Value Alerts" in html
    assert "Critical Pulse Alarm MP3" in html


def test_page_api_registry_and_envelope_support_alertcenter():
    definition = get_dashboard_page_api_definition("alertcenter")
    assert definition is not None
    payload = build_alert_center(alert_rows=[{"event_type": "TARGET_HIT", "severity": "CRITICAL", "message": "target"}]).to_dict()
    envelope = build_page_payload_envelope(
        page_id="alertcenter",
        payload=payload,
        selected_symbol="NIFTY",
        mode="PAPER",
        start=None,
        end=None,
        requested_limit=999999,
    )
    assert envelope["status"] == "OK"
    assert envelope["data_contract_key"] == "alert_center"
    assert envelope["safety_contract"]["telegram_api_call"] is False
    assert envelope["row_limit"]["clamped"] is True


def test_cockpit_execution_and_journal_drilldowns_include_alert_center():
    assert any(page_id == "alertcenter" for _, page_id, _ in DRILLDOWN_LINKS)
    execution = build_execution_truth(
        selected_symbol="NIFTY",
        executions=[{"order_state": "FULL_FILL", "protection_status": "VERIFIED", "broker_position_synced": True, "fill_verified": True}],
    ).to_dict()
    assert any(link.get("page_id") == "alertcenter" for link in execution.get("drilldown_links", []))
    journal = build_trade_review_journal(alerts=[{"event_type": "PROTECTION_MISSING", "message": "alert"}]).to_dict()
    assert any(link.get("page_id") == "alertcenter" for link in journal.get("drilldown_links", []))


def test_alert_center_contract_no_external_flow_flags():
    contract = build_alert_center(alert_rows=[{"event_type": "LIVE_ORDER_REJECTED", "severity": "CRITICAL"}]).to_dict()
    safety = contract["safety_contract"]
    assert safety["broker_kite_call"] is False
    assert safety["telegram_api_call"] is False
    assert safety["telegram_send_from_dashboard"] is False
    assert safety["order_api_call"] is False
    assert safety["historical_fetch_from_dashboard"] is False
    assert safety["decision_recompute_from_dashboard"] is False
