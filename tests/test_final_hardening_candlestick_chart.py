from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML
from optionedge_ai.realtime_dashboard.data_service import RealtimeDashboardDataService


def test_zerodha_style_chart_markup_and_labels_exist():
    html = DASHBOARD_HTML
    assert "Zerodha-style Candlestick Chart" in html
    assert "chartOhlcLabel" in html
    assert "chartTimeframeLabel" in html
    assert "chartSymbolLabel" in html
    assert "chartLatestPriceLabel" in html
    assert "Y-axis: Price" in html
    assert "X-axis: Candle time/index" in html
    assert "fake candles are never generated" in html


def test_live_chart_payload_empty_state_does_not_fake_candles(tmp_path):
    service = RealtimeDashboardDataService(csv_base_path=str(tmp_path / "logs"))
    payload = service.live_chart_payload("NIFTY", "5m")
    assert payload["candles"] == []
    assert payload["diagnostics"]
    assert "No candle data" in payload["diagnostics"][0]


def test_live_chart_payload_uses_only_published_candle_rows(tmp_path):
    candle_dir = tmp_path / "logs" / "candles"
    candle_dir.mkdir(parents=True)
    (candle_dir / "candles.csv").write_text(
        "timestamp,instrument,timeframe,open,high,low,close,volume\n"
        "2099-01-01T09:15:00,NIFTY,5m,100,110,95,108,1000\n",
        encoding="utf-8",
    )
    service = RealtimeDashboardDataService(csv_base_path=str(tmp_path / "logs"))
    payload = service.live_chart_payload("NIFTY", "5m", "2099-01-01", "2099-01-01")
    assert len(payload["candles"]) == 1
    assert payload["candles"][0]["open"] == 100.0
