from __future__ import annotations

import hashlib
from pathlib import Path

from optionedge_ai.realtime_dashboard.dashboard_guidance import (
    DashboardGuidanceBuilder,
    build_dashboard_guidance,
)
from optionedge_ai.realtime_dashboard.page_registry import get_page_definition, render_dashboard_page
from optionedge_ai.realtime_dashboard.page_api import get_dashboard_page_api_definition, build_page_payload_envelope
from optionedge_ai.realtime_dashboard.data_service import RealtimeDashboardDataService
from optionedge_ai.realtime_dashboard.unified_cockpit import build_unified_daily_cockpit

LAUNCH_HASH = "3ab49909925c23f5c34f7034e26b57f175d77ba58c3f51f770310d5b01b99120"


def test_dashboard_guidance_contract_builds_from_registry_metadata():
    contract = build_dashboard_guidance(selected_symbol="NIFTY", mode="PAPER", user_role="TRADER").to_dict()
    assert contract["selected_symbol"] == "NIFTY"
    assert contract["mode"] == "PAPER"
    assert contract["user_role"] == "TRADER"
    assert len(contract["quick_start_steps"]) >= 5
    assert len(contract["daily_workflow_steps"]) >= 5
    page_ids = {r["page_id"] for r in contract["page_guidance_rows"]}
    for required in {"commandcockpit", "decisiontruth", "optionchainpro", "strategyscenario", "executiontruth", "positionrisk", "backtestreplaytrust", "tradereviewjournal", "alertcenter", "runtimecontrol", "configgovernance"}:
        assert required in page_ids
    assert contract["safety_contract"]["broker_kite_call"] is False
    assert contract["safety_contract"]["telegram_send_from_dashboard"] is False
    assert contract["safety_contract"]["historical_fetch_from_dashboard"] is False
    assert contract["safety_contract"]["decision_recompute_from_dashboard"] is False


def test_guide_page_registered_and_page_api_includes_dashboardguide():
    definition = get_page_definition("dashboardguide")
    assert definition is not None
    assert definition.nav_group == "Help & UAT"
    assert definition.data_contract_key == "dashboard_guidance"
    api_def = get_dashboard_page_api_definition("dashboardguide")
    assert api_def is not None
    assert api_def.api_path == "/api/dashboard/page/dashboardguide"
    assert api_def.safety_contract["broker_kite_call"] is False


def test_guide_page_renders_required_sections():
    html = render_dashboard_page("dashboardguide")
    assert "Dashboard User Guide / UAT Checklist" in html
    assert "What to open first" in html
    assert "Daily Trading Workflow" in html
    assert "Page-by-Page Guidance" in html
    assert "Status Legend" in html
    assert "UAT Checklist" in html
    assert "Troubleshooting" in html
    assert "Glossary" in html
    assert "No broker/Kite/Telegram/order calls" in html


def test_guidance_contains_uat_sections_and_status_legend():
    payload = build_dashboard_guidance().to_dict()
    sections = {r["section"] for r in payload["uat_checklist_rows"]}
    for section in {"Startup validation", "Data truth validation", "Broker truth validation", "Decision truth validation", "Option chain validation", "Execution safety validation", "Position risk validation", "Alert/siren validation", "Backtest/replay validation", "Trade review validation"}:
        assert section in sections
    legend = " ".join(r["status"] for r in payload["status_legend_rows"])
    assert "GREEN" in legend and "AMBER" in legend and "RED" in legend and "DATA_MISSING" in legend


def test_guidance_safe_and_unsafe_actions_are_professional_english():
    payload = build_dashboard_guidance().to_dict()
    safe_text = " ".join(str(r) for r in payload["safe_action_rows"])
    unsafe_text = " ".join(str(r) for r in payload["unsafe_action_rows"])
    assert "Wait" in safe_text
    assert "Execution Truth" in safe_text
    assert "Do not" in unsafe_text
    assert "missing option-chain" in unsafe_text


def test_dashboard_guidance_payload_does_not_call_external_flows(tmp_path: Path):
    service = RealtimeDashboardDataService(db_url=f"sqlite:///{tmp_path / 'missing.db'}", csv_base_path=str(tmp_path))
    payload = service.dashboard_guidance_payload(None, None, "PAPER", "NIFTY")
    assert payload["status"] == "OK"
    assert payload["broker_kite_call"] is False
    assert payload["telegram_api_call"] is False
    assert payload["telegram_send_from_dashboard"] is False
    assert payload["order_api_call"] is False
    assert payload["historical_fetch_from_dashboard"] is False
    assert payload["decision_recompute_from_dashboard"] is False
    assert payload["payload"]["selected_symbol"] == "NIFTY"


def test_page_api_envelope_works_for_dashboardguide():
    payload = build_dashboard_guidance().to_dict()
    envelope = build_page_payload_envelope(
        page_id="dashboardguide",
        payload=payload,
        selected_symbol="NIFTY",
        mode="PAPER",
        start="2026-05-31",
        end="2026-05-31",
        requested_limit=999999,
    )
    assert envelope["status"] == "OK"
    assert envelope["data_contract_key"] == "dashboard_guidance"
    assert envelope["row_limit"]["clamped"] is True
    assert envelope["safety_contract"]["broker_kite_call"] is False


def test_cockpit_drilldown_includes_dashboard_user_guide():
    cockpit = build_unified_daily_cockpit(
        selected_symbol="NIFTY",
        mode="PAPER",
        decisions=[],
        candidates=[],
        alerts=[],
        open_positions=[],
        trades=[],
        market_predictions=[],
        chart_events=[],
        backtest_reports=[],
        readiness_checks=[],
        capital_events=[],
        kpis={},
        data={},
    ).to_dict()
    assert any(link.get("page_id") == "dashboardguide" for link in cockpit["drilldown_links"])


def test_recent_phase_pages_still_render():
    for page_id in ["alertcenter", "tradereviewjournal", "backtestreplaytrust", "strategyscenario", "optionchainpro", "positionrisk", "executiontruth", "commandcockpit", "configgovernance", "runtimecontrol", "decisiontruth"]:
        html = render_dashboard_page(page_id)
        assert page_id in html


def test_launch_json_preserved():
    path = Path(".vscode/launch.json")
    assert path.exists()
    assert hashlib.sha256(path.read_bytes()).hexdigest() == LAUNCH_HASH
