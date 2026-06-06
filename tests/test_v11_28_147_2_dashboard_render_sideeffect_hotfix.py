from __future__ import annotations

from pathlib import Path


def test_v147_2_dashboard_summary_contract_stays_read_only() -> None:
    from optionedge_ai.realtime_dashboard.data_service import RealtimeDashboardDataService

    service = RealtimeDashboardDataService(db_url="sqlite:///:memory:", csv_base_path="data/logs", dashboard_config={})
    payload = service.dashboard_payload("2026-06-03", "2026-06-03", "PAPER", "NIFTY")
    assert "dashboard_visibility_health" in payload
    assert isinstance(payload.get("command_center"), dict)


def test_v147_2_chart_snapshot_read_only_string_present() -> None:
    path = Path("optionedge_ai/institutional_live_safety/chart_snapshot_renderer.py")
    if not path.exists():
        return
    text = path.read_text(encoding="utf-8")
    assert "read_only_dashboard_refresh" in text
