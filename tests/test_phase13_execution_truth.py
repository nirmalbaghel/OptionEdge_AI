from __future__ import annotations

from pathlib import Path

from optionedge_ai.realtime_dashboard.execution_truth import (
    ExecutionTruthDataContract,
    OrderLifecycleState,
    build_execution_truth,
    classify_execution_truth,
    classify_slippage,
    normalize_order_lifecycle_state,
)
from optionedge_ai.realtime_dashboard.page_registry import get_page_definition, render_dashboard_page
from optionedge_ai.realtime_dashboard.page_renderers.execution_truth_page import EXECUTION_TRUTH_SECTION_IDS, render_execution_truth_page
from optionedge_ai.realtime_dashboard.page_renderers.unified_daily_cockpit_page import render_unified_daily_cockpit_page
from optionedge_ai.realtime_dashboard.unified_cockpit import build_unified_daily_cockpit


def test_execution_truth_data_contract_builds_from_published_rows():
    payload = build_execution_truth(
        selected_symbol="NIFTY",
        mode="PAPER",
        executions=[{
            "trade_id": "T1", "decision_id": "D1", "order_id": "O1", "broker_order_id": "B1",
            "symbol": "NIFTY", "strategy": "bull_call_spread", "mode": "PAPER", "order_state": "FULL_FILL",
            "expected_price": 10.0, "average_fill_price": 10.3, "expected_slippage": 0.5, "actual_slippage": 0.3,
            "filled_quantity": 50, "remaining_quantity": 0, "fill_verified": "YES", "protection_status": "VERIFIED",
            "broker_position_synced": "SYNCED", "position_mismatch_status": "NO", "timestamp": "2026-05-31T09:30:00",
        }],
        lifecycle_rows=[], broker_reconciliation=[], open_positions=[], closed_trades=[], smart_execution=[], execution_quality=[], position_state=[], alerts=[],
    ).to_dict()
    assert payload["selected_symbol"] == "NIFTY"
    assert payload["summary"]["total_rows"] == 1
    assert payload["order_lifecycle"][0]["execution_truth_status"] == "EXECUTION_SAFE"
    assert payload["safety_contract"]["broker_kite_call"] is False
    assert payload["safety_contract"]["telegram_api_call"] is False
    assert payload["safety_contract"]["order_api_call"] is False


def test_order_lifecycle_states_classify_correctly():
    cases = {
        "planned order": OrderLifecycleState.PLANNED,
        "submitted": OrderLifecycleState.SUBMITTED,
        "broker acknowledged": OrderLifecycleState.BROKER_ACKNOWLEDGED,
        "exchange accepted": OrderLifecycleState.EXCHANGE_ACCEPTED,
        "partial fill": OrderLifecycleState.PARTIAL_FILL,
        "filled": OrderLifecycleState.FULL_FILL,
        "rejected": OrderLifecycleState.REJECTED,
        "cancelled": OrderLifecycleState.CANCELLED,
        "sl placed": OrderLifecycleState.SL_PLACED,
        "target placed": OrderLifecycleState.TARGET_PLACED,
        "protection verified": OrderLifecycleState.PROTECTION_VERIFIED,
        "protection missing": OrderLifecycleState.PROTECTION_MISSING,
        "fill unverified": OrderLifecycleState.FILL_UNVERIFIED,
        "broker desync": OrderLifecycleState.BROKER_DESYNC,
        "position mismatch": OrderLifecycleState.POSITION_MISMATCH,
        "closed": OrderLifecycleState.CLOSED,
    }
    for status, expected in cases.items():
        assert normalize_order_lifecycle_state({"status": status}) == expected


def test_execution_truth_status_rules():
    assert classify_execution_truth(state=OrderLifecycleState.FULL_FILL, protection_status="VERIFIED", fill_verified="YES", broker_position_synced="SYNCED")[0] == "EXECUTION_SAFE"
    assert classify_execution_truth(state=OrderLifecycleState.PARTIAL_FILL, remaining_quantity=25, protection_status="VERIFIED", fill_verified="YES", broker_position_synced="SYNCED")[0] == "EXECUTION_PARTIAL"
    assert classify_execution_truth(state=OrderLifecycleState.REJECTED, protection_status="VERIFIED", fill_verified="YES", broker_position_synced="SYNCED")[0] == "EXECUTION_FAILED"
    assert classify_execution_truth(state=OrderLifecycleState.FULL_FILL, protection_status="VERIFIED", fill_verified="NO", broker_position_synced="SYNCED")[0] == "UNSAFE_FILL_UNVERIFIED"
    assert classify_execution_truth(state=OrderLifecycleState.FULL_FILL, protection_status="MISSING", fill_verified="YES", broker_position_synced="SYNCED")[0] == "UNSAFE_PROTECTION_MISSING"
    assert classify_execution_truth(state=OrderLifecycleState.FULL_FILL, protection_status="VERIFIED", fill_verified="YES", broker_position_synced="DESYNC")[0] == "UNSAFE_BROKER_DESYNC"
    assert classify_execution_truth(state=OrderLifecycleState.FULL_FILL, protection_status="VERIFIED", fill_verified="YES", broker_position_synced="SYNCED", position_mismatch_status="MISMATCH")[0] == "UNSAFE_POSITION_MISMATCH"
    assert classify_execution_truth(state=OrderLifecycleState.UNKNOWN)[0] == "EXECUTION_UNKNOWN"


def test_slippage_truth_classification():
    assert classify_slippage(1.0, 0.5) == "SLIPPAGE_OK"
    assert classify_slippage(1.0, 1.5) == "SLIPPAGE_WARN"
    assert classify_slippage(1.0, 3.0) == "SLIPPAGE_BREACH"
    assert classify_slippage("", "") == "SLIPPAGE_UNKNOWN"
    assert classify_slippage("", 0.25) == "SLIPPAGE_OK"


def test_execution_truth_page_registered_and_metadata():
    page = get_page_definition("executiontruth")
    assert page is not None
    assert page.nav_group == "Trades & Execution"
    assert page.title == "Execution Truth / Order Blotter"
    assert page.data_contract_key == "execution_truth"
    assert page.supports_selected_symbol is True
    assert "ADMIN" in page.required_roles
    assert "TRADER" in page.required_roles
    assert "VIEWER" in page.required_roles
    assert "DEVELOPER_SUPPORT" in page.required_roles


def test_execution_truth_page_renders_summary_tables_and_empty_state():
    html = render_dashboard_page("executiontruth")
    assert "Execution Truth / Order Blotter" in html
    for section_id in EXECUTION_TRUTH_SECTION_IDS:
        assert section_id in html
    assert "Order Lifecycle Table" in html
    assert "Fill Verification Table" in html
    assert "Protection Verification Table" in html
    assert "Broker Sync Table" in html
    assert "Slippage Table" in html
    assert "No fake zeros" in html
    assert "No broker/Kite/Telegram/order API" in html


def test_execution_truth_page_renders_bound_rows_without_fake_zeros():
    payload = build_execution_truth(
        selected_symbol="NIFTY",
        executions=[{"trade_id": "T2", "order_id": "O2", "symbol": "NIFTY", "status": "PROTECTION_MISSING", "fill_verified": "YES", "protection_status": "MISSING", "broker_position_synced": "SYNCED"}],
    ).to_dict()
    html = render_execution_truth_page(payload)
    assert "T2" in html
    assert "UNSAFE_PROTECTION_MISSING" in html
    assert payload["empty_state"]["fake_zeros"] is False


def test_phase12_cockpit_drilldown_includes_execution_truth_link():
    payload = build_unified_daily_cockpit(selected_symbol="NIFTY", mode="PAPER", decisions=[], candidates=[], alerts=[], open_positions=[], trades=[], market_predictions=[], chart_events=[], backtest_reports=[], readiness_checks=[], capital_events=[], kpis={}, data={}).to_dict()
    links = {row["page_id"] for row in payload["drilldown_links"]}
    assert "executiontruth" in links
    html = render_unified_daily_cockpit_page(payload)
    assert "Execution Truth / Order Blotter" in html
    assert "data-target-page='executiontruth'" in html or 'data-target-page="executiontruth"' in html


def test_old_execution_related_pages_still_exist_in_dashboard_html():
    from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML

    assert "page-positioncontrol" in DASHBOARD_HTML or "page-position" in DASHBOARD_HTML
    assert "Trade Lifecycle" in DASHBOARD_HTML or "lifecycle" in DASHBOARD_HTML.lower()
    assert "Broker Truth" in DASHBOARD_HTML or "brokertruth" in DASHBOARD_HTML.lower()
    assert "executionTruthPage" in DASHBOARD_HTML
    assert "unifiedCockpitPage" in DASHBOARD_HTML
    assert "runtimeControlPage" in DASHBOARD_HTML
    assert "configGovernancePage" in DASHBOARD_HTML


def test_execution_truth_sources_do_not_import_broker_kite_telegram_order_or_decision_pipeline():
    checked_files = [
        Path("optionedge_ai/realtime_dashboard/execution_truth.py"),
        Path("optionedge_ai/realtime_dashboard/page_renderers/execution_truth_page.py"),
    ]
    for file in checked_files:
        text = file.read_text(encoding="utf-8")
        import_lines = "\n".join(line.strip().lower() for line in text.splitlines() if line.strip().startswith(("import ", "from ")))
        assert "kite" not in import_lines
        assert "telegram" not in import_lines
        assert "order_api" not in import_lines
        assert "decision_pipeline" not in import_lines
        assert "subprocess" not in import_lines
