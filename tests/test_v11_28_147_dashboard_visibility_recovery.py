from __future__ import annotations

import csv
import importlib
import json
from pathlib import Path

from optionedge_ai.realtime_dashboard.data_service import RealtimeDashboardDataService
from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML, render_dashboard_html


def test_tradingwarroom_landing_alias_resolves_to_registry_page() -> None:
    html = render_dashboard_html({
        "auth_mode": "admin-direct",
        "runtime_mode": "PAPER",
        "scan_status": "AUTO PAPER REQUESTED",
        "kite_token_source": "CONFIG TOKEN",
        "landing_page": "tradingwarroom",
    })
    assert "function dashboardPageAlias" in html
    assert "tradingwarroom:'tradingwarroom'" in html
    assert "showPage(dashboardPageAlias" in html
    assert "page-tradingwarroom" in html


def test_dashboard_visibility_health_reports_rows_and_source_files(tmp_path: Path) -> None:
    logs = tmp_path / "logs"
    folder = logs / "decision_summary"
    folder.mkdir(parents=True)
    path = folder / "decision_summary_2026-06-03.csv"
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=["timestamp", "instrument", "mode", "status", "primary_reject_reason"])
        writer.writeheader()
        writer.writerow({
            "timestamp": "2026-06-03T13:06:58",
            "instrument": "NIFTY",
            "mode": "PAPER",
            "status": "NO_TRADE",
            "primary_reject_reason": "MARKET_REGIME_NO_TRADE",
        })
    svc = RealtimeDashboardDataService(db_url=f"sqlite:///{tmp_path / 'missing.db'}", csv_base_path=str(logs), dashboard_config={})
    payload = svc.dashboard_visibility_health_payload("2026-06-03", "2026-06-03", "PAPER", "NIFTY")
    assert payload["status"] == "VISIBLE_DATA_AVAILABLE"
    assert payload["total_rows_loaded"] >= 1
    assert any(src["category"] == "decision_summary" for src in payload["sources"])


def test_dashboard_summary_contains_visibility_health_contract(tmp_path: Path) -> None:
    logs = tmp_path / "logs"
    logs.mkdir(parents=True)
    svc = RealtimeDashboardDataService(db_url=f"sqlite:///{tmp_path / 'missing.db'}", csv_base_path=str(logs), dashboard_config={})
    payload = svc.dashboard_payload("2026-06-03", "2026-06-03", "PAPER", "NIFTY")
    health = payload.get("dashboard_visibility_health")
    assert isinstance(health, dict)
    assert "likely_blank_reason" in health
    assert "recommended_action" in health


def test_dashboard_visibility_modules_import_cleanly() -> None:
    for module in [
        "optionedge_ai.realtime_dashboard.visibility_health",
        "optionedge_ai.realtime_dashboard.data_service",
        "optionedge_ai.realtime_dashboard.server",
    ]:
        importlib.import_module(module)


def test_chart_snapshot_renderer_handles_invalid_rows_without_min_empty_sequence() -> None:
    from optionedge_ai.institutional_live_safety.chart_snapshot_renderer import ChartSnapshotRenderer

    renderer = ChartSnapshotRenderer()
    result = renderer.render_svg("NIFTY", [{"event": "not_a_candle"}], persist=False)
    assert result["status"] == "GENERATED_READ_ONLY"
    assert result["snapshot_path"] == ""
    assert result["read_only_dashboard_refresh"] is True


def test_institutional_live_safety_dashboard_pages_are_read_only_for_chart_snapshots(tmp_path: Path) -> None:
    from optionedge_ai.institutional_live_safety import InstitutionalLiveSafetyOrchestrator

    snapshot_dir = tmp_path / "chart_snapshots"
    orch = InstitutionalLiveSafetyOrchestrator({"chart_snapshot_dir": str(snapshot_dir)})
    pages = orch.build_dashboard_pages(
        symbol="NIFTY",
        start="2026-06-03",
        end="2026-06-03",
        mode="PAPER",
        data={"chart_events": [{"event": "not_a_candle"}]},
        trades=[],
        closed_trades=[],
        decisions=[],
        candidates=[],
        open_positions=[],
        executions=[],
        alerts=[],
        backtest_reports=[],
    )
    summary = pages["chart_snapshot"]["summary"][0]
    assert summary["status"] == "SKIPPED_READ_ONLY_DASHBOARD_REFRESH"
    assert summary["snapshot_path"] == ""
    assert summary["read_only_dashboard_refresh"] is True
    assert not snapshot_dir.exists()
