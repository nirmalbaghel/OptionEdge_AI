from pathlib import Path

from optionedge_ai.realtime_dashboard.data_service import RealtimeDashboardDataService
from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML


def test_live_chart_cockpit_ui_elements_present():
    required = [
        'id="live-cockpit"',
        'id="candleCanvas"',
        'id="decisionPanel"',
        'id="optionPanel"',
        'id="positionTable"',
        'id="lifecycleTimeline"',
        'Trading Command Center',
        'AI-powered NIFTY/BANKNIFTY options command center',
    ]
    missing = [item for item in required if item not in DASHBOARD_HTML]
    assert not missing


def test_live_chart_payload_reads_candles_and_builds_overlays(tmp_path: Path):
    log_dir = tmp_path / "logs" / "candles"
    log_dir.mkdir(parents=True)
    (log_dir / "candles_2026-05-20.csv").write_text(
        "timestamp,instrument,timeframe,open,high,low,close,volume\n"
        "2026-05-20T09:15:00,NIFTY,5m,100,105,99,104,1000\n"
        "2026-05-20T09:20:00,NIFTY,5m,104,108,103,107,1200\n",
        encoding="utf-8",
    )
    svc = RealtimeDashboardDataService(db_url=f"sqlite:///{tmp_path / 'x.db'}", csv_base_path=str(tmp_path / "logs"))
    payload = svc.live_chart_payload("NIFTY", "5m", "2026-05-20", "2026-05-20")
    assert payload["instrument"] == "NIFTY"
    assert len(payload["candles"]) == 2
    assert "ema20" in payload["indicators"]
    assert payload["freshness"]["last_candle_time"]
