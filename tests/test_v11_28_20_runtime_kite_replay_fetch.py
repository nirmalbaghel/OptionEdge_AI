from pathlib import Path

from optionedge_ai.backtesting.datewise_replay_service import DatewiseReplayBacktestService
from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML
from optionedge_ai.realtime_dashboard.server import RealtimeDashboardServer


class FailingFetcher:
    def fetch_index_1m_candles(self, instrument, date):
        class R:
            status = "KITE_UNAVAILABLE"
            file_path = ""
            error = "Missing broker.api_key or broker.access_token"
        return R()


def test_datewise_replay_uses_runtime_fetch_message_not_manual_csv(tmp_path):
    svc = DatewiseReplayBacktestService(historical_dir=str(tmp_path), output_dir=str(tmp_path / "reports"), historical_fetcher=FailingFetcher())
    payload = svc.run("NIFTY", "2026-05-25")
    assert payload["status"] == "NO_INTRADAY_DATA"
    assert payload["manual_csv_required"] is False
    assert "Selected-date 1-minute candles" in payload["message"]
    assert "non-dashboard workflow" in payload["message"]
    assert "Put file at data/historical" not in payload["message"]


def test_dashboard_has_safe_source_status_controls_not_runtime_fetch_buttons():
    assert "/api/backtest-source-data" in DASHBOARD_HTML
    assert "/api/option-replay-source-data" in DASHBOARD_HTML
    assert "Check Local Kite Data Status" in DASHBOARD_HTML
    assert "Check Option Replay Source Status" in DASHBOARD_HTML
    assert "Dashboard does not fetch broker history" in DASHBOARD_HTML
    assert "data template" not in DASHBOARD_HTML


def test_server_has_runtime_source_endpoints():
    text = Path("optionedge_ai/realtime_dashboard/server.py").read_text(encoding="utf-8")
    assert "/api/backtest-source-data" in text
    assert "/api/option-replay-source-data" in text
    assert "/api/backtest-source-download" in text
    assert "/api/option-replay-source-download" in text
