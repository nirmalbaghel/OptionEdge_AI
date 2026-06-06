from pathlib import Path

from optionedge_ai.realtime_dashboard.production_readiness import (
    EXPECTED_LAUNCH_HASH,
    ProductionReadinessAuditBuilder,
    build_production_readiness,
)
from optionedge_ai.realtime_dashboard.page_registry import get_page_definition, render_dashboard_page
from optionedge_ai.realtime_dashboard.page_api import get_dashboard_page_api_definition
from optionedge_ai.realtime_dashboard.data_service import RealtimeDashboardDataService
from optionedge_ai.realtime_dashboard.dashboard_guidance import build_dashboard_guidance

ROOT = Path(__file__).resolve().parents[1]


def test_production_readiness_contract_builds_from_registry_metadata():
    contract = build_production_readiness(project_root=ROOT).to_dict()
    assert contract["product_name"] == "OptionEdge_AI"
    assert contract["release_version"].startswith("v11_28_85_Phase22")
    assert any(row["page_id"] == "productionreadiness" for row in contract["page_inventory_rows"])
    assert any(row["endpoint"] == "/api/dashboard/production-readiness" for row in contract["endpoint_inventory_rows"])
    assert contract["safety_contract"]["broker_kite_call"] is False


def test_production_readiness_page_registered_and_renders_core_sections():
    page = get_page_definition("productionreadiness")
    assert page is not None
    assert page.data_contract_key == "production_readiness"
    html = render_dashboard_page("productionreadiness", build_production_readiness(project_root=ROOT).to_dict())
    assert "Production Readiness / Freeze Report" in html
    assert "Phase Completion Matrix" in html
    assert "Dashboard Page Inventory" in html
    assert "Endpoint / Page API Inventory" in html
    assert "Safety Contract Matrix" in html
    assert "Static Safety Scan" in html
    assert "Delivery Pack Manifest" in html


def test_endpoint_data_contract_is_read_only_and_no_send_fetch_recompute():
    service = RealtimeDashboardDataService()
    payload = service.production_readiness_payload(None, None, "PAPER", "NIFTY")
    assert payload["status"] == "OK"
    assert payload["broker_kite_call"] is False
    assert payload["telegram_send_from_dashboard"] is False
    assert payload["order_api_call"] is False
    assert payload["historical_fetch_from_dashboard"] is False
    assert payload["decision_recompute_from_dashboard"] is False
    assert payload["payload"]["safety_contract"]["live_trading_from_dashboard"] is False


def test_page_api_registry_includes_productionreadiness_and_envelope_works():
    definition = get_dashboard_page_api_definition("productionreadiness")
    assert definition is not None
    assert definition.data_contract_key == "production_readiness"
    service = RealtimeDashboardDataService()
    envelope = service.dashboard_page_payload("productionreadiness", None, None, "PAPER", "NIFTY", limit=5)
    assert envelope["status"] == "OK"
    assert envelope["page_id"] == "productionreadiness"
    assert envelope["data_contract_key"] == "production_readiness"
    assert envelope["safety_contract"]["order_api_call"] is False


def test_static_safety_scan_reports_explicit_status_not_silent():
    rows = ProductionReadinessAuditBuilder(project_root=ROOT).static_safety_scan()
    assert rows
    statuses = {row["status"] for row in rows}
    assert statuses <= {"PASS", "WARNING", "FAIL", "NOT_APPLICABLE"}
    assert all("pattern" in row and "file" in row and "detail" in row for row in rows)


def test_launch_json_hash_preserved():
    status = build_production_readiness(project_root=ROOT).to_dict()["launch_profile_status"]
    assert status["hash"] == EXPECTED_LAUNCH_HASH
    assert status["hash_matches_expected"] is True


def test_user_guide_includes_production_readiness_drilldown():
    guide = build_dashboard_guidance(selected_symbol="NIFTY", mode="PAPER", user_role="TRADER").to_dict()
    assert any(link["page_id"] == "productionreadiness" for link in guide["drilldown_links"])
    assert any(row.get("page_id") == "productionreadiness" for row in guide["page_guidance_rows"])


def test_previous_phase_pages_still_render():
    for page_id in [
        "dashboardguide", "alertcenter", "tradereviewjournal", "backtestreplaytrust", "strategyscenario",
        "optionchainpro", "positionrisk", "executiontruth", "commandcockpit", "configgovernance",
        "runtimecontrol", "decisiontruth",
    ]:
        html = render_dashboard_page(page_id, {})
        assert "<section" in html


def test_docs_delivery_manifest_files_exist():
    for rel in [
        "docs/FINAL_PRODUCTION_READINESS_FREEZE_REPORT.md",
        "docs/FINAL_DASHBOARD_PAGE_INVENTORY.md",
        "docs/FINAL_SAFE_TEST_COMMANDS.md",
    ]:
        assert (ROOT / rel).exists()


def test_no_broker_kite_telegram_order_historical_fetch_flow_in_tests():
    payload = build_production_readiness(project_root=ROOT).to_dict()
    contract = payload["safety_contract"]
    assert contract["broker_kite_call"] is False
    assert contract["telegram_send_from_dashboard"] is False
    assert contract["order_api_call"] is False
    assert contract["historical_fetch_from_dashboard"] is False
    assert contract["decision_recompute_from_dashboard"] is False
