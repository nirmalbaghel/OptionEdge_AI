from optionedge_ai.realtime_dashboard.data_service import RealtimeDashboardDataService
from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML
from optionedge_ai.realtime_dashboard.live_chart_cockpit_candle_diagnostics import build_live_chart_cockpit_diagnostics


def test_live_chart_cockpit_no_ohlc_has_institutional_diagnostics():
    diag = build_live_chart_cockpit_diagnostics(
        candles=[],
        context_data={
            "decision_summary": [{"instrument": "NIFTY", "chart_direction": "BULLISH", "chart_score": 72, "timestamp": "2026-06-03T09:20:00"}],
            "unified_candle_mtf_truth": [{"instrument": "NIFTY", "timeframe": "5m", "missing_timeframes": "15m", "skipped_timeframes": "1m,3m"}],
        },
        instrument="NIFTY",
        timeframe="5minute",
        start="2026-06-03",
        end="2026-06-03",
        candle_enabled=True,
    )
    assert diag["candle_data_status"] == "NO_OHLC_FALLBACK_DIAGNOSTIC_AVAILABLE"
    assert diag["selected_timeframe"] == "5m"
    assert diag["dashboard_fallback_used"] is True
    assert diag["fake_ohlc_generated"] is False
    assert "15m" in diag["missing_timeframes"]
    assert "1m" in diag["skipped_timeframes"]
    assert diag["institutional_diagnostic_panel"]["chart_direction"] == "BULLISH"


def test_live_chart_payload_replaces_old_generic_message_with_contract(tmp_path):
    service = RealtimeDashboardDataService(
        db_url=f"sqlite:///{tmp_path/'empty.db'}",
        csv_base_path=str(tmp_path / "logs"),
        dashboard_config={"payload_cache_ttl_seconds": 0, "dashboard_candles": {"enabled": True, "default_timeframe": "5m"}},
    )
    payload = service.live_chart_payload("NIFTY", "5m", "2026-06-03", "2026-06-03")
    assert payload["candles"] == []
    assert "candle_diagnostics" in payload
    assert payload["candle_diagnostics"]["old_generic_message_replaced"] is True
    # The old string must not be the only visible content; the new contract carries structured diagnostics.
    assert "institutional_diagnostic_panel" in payload
    assert payload["candle_diagnostics"]["chart_render_status"] in {"NO_CHARTABLE_DATA", "DIAGNOSTIC_ONLY_NO_OHLC"}


def test_live_chart_page_health_and_render_health_include_candle_fields(tmp_path):
    service = RealtimeDashboardDataService(
        db_url=f"sqlite:///{tmp_path/'empty.db'}",
        csv_base_path=str(tmp_path / "logs"),
        dashboard_config={"payload_cache_ttl_seconds": 0},
    )
    summary = service.dashboard_payload("2026-06-03", "2026-06-03", "PAPER", "NIFTY")
    assert "live_chart_cockpit_summary" in summary
    assert "candle_data_availability_summary" in summary
    assert summary["live_chart_cockpit_summary"]["fake_ohlc_generated"] is False
    page_health = service.dashboard_page_health_payload("2026-06-03", "2026-06-03", "PAPER", "NIFTY")
    chart_rows = [r for r in page_health["per_page"] if r["page_id"] == "chart"]
    assert chart_rows
    assert "candle_data_status" in chart_rows[0]
    assert "selected_timeframe" in chart_rows[0]
    render_health = service.dashboard_render_health_payload("2026-06-03", "2026-06-03", "PAPER", "NIFTY")
    assert "live_chart_cockpit_status" in render_health
    assert render_health["live_chart_cockpit_error_closed"] is True


def test_live_chart_no_data_state_is_explicitly_paused_not_crashed():
    assert "Chart paused - not a crash" in DASHBOARD_HTML
    assert "Chart paused: real OHLC candles unavailable" in DASHBOARD_HTML
    assert "Dashboard will not fabricate candles" in DASHBOARD_HTML
    assert "oeRenderNoCandlePlaceholder" in DASHBOARD_HTML
