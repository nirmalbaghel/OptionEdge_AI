from pathlib import Path

DASHBOARD_ROOT = Path("optionedge_ai/realtime_dashboard")
PROHIBITED = ["KiteConnect", "place_order(", "modify_order(", "cancel_order(", "send_telegram(", "TelegramBot(", "fetch_index_1m_candles(", "fetch_option_premiums("]


def test_dashboard_modules_have_no_direct_broker_order_or_telegram_send_calls():
    findings = []
    for path in DASHBOARD_ROOT.rglob("*.py"):
        if path.name == "production_readiness.py":
            # This module contains static scan token names as strings for reporting; it does not call them.
            continue
        text = path.read_text(encoding="utf-8")
        for token in PROHIBITED:
            if token in text:
                # data_service may mention disabled source endpoints but must not call fetch methods.
                findings.append(f"{path}:{token}")
    assert findings == []


def test_dashboard_html_does_not_generate_fake_market_data():
    html = Path("optionedge_ai/realtime_dashboard/html_page.py").read_text(encoding="utf-8")
    lowered = html.lower()
    assert "fake candles are never generated" in lowered
    assert "math.random" not in lowered
    assert "dummy candle =" not in lowered
    assert "fake instrument =" not in lowered
    assert "dummy option_chain_row" not in lowered


def test_dashboard_html_does_not_claim_runtime_kite_historical_fetch():
    html = Path("optionedge_ai/realtime_dashboard/html_page.py").read_text(encoding="utf-8")
    lowered = html.lower()
    forbidden_claims = [
        "dashboard will fetch kite historical",
        "fetched from kite historical_data at runtime",
        "runtime kite option premium",
    ]
    assert [claim for claim in forbidden_claims if claim in lowered] == []
    assert "approved collector/runtime workflow" in lowered


def test_dashboard_backtest_payload_does_not_fetch_historical_data(tmp_path):
    from optionedge_ai.realtime_dashboard.data_service import RealtimeDashboardDataService

    class ExplodingFetcher:
        def fetch_index_1m_candles(self, instrument, date):
            raise AssertionError("dashboard Date Backtest/Replay Pro must not fetch historical Kite data")

    svc = RealtimeDashboardDataService(
        db_url=f"sqlite:///{tmp_path / 'x.db'}",
        csv_base_path=str(tmp_path / "logs"),
        dashboard_config={"historical_data_dir": str(tmp_path / "historical")},
    )
    svc.datewise_backtester.historical_fetcher = ExplodingFetcher()

    date_payload = svc.datewise_backtest_payload("NIFTY", "2026-05-29")
    replay_payload = svc.backtest_replay_pro_payload("BANKNIFTY", "2026-05-29")

    assert date_payload["status"] == "NO_INTRADAY_DATA"
    assert replay_payload["status"] == "NO_INTRADAY_DATA"
    assert "LOCAL_PRECOLLECTED" in date_payload.get("expected_runtime_source", "")
    assert "LOCAL_PRECOLLECTED" in replay_payload.get("expected_runtime_source", "")
    assert "KITE_RUNTIME_FETCH" not in str(date_payload)
    assert "KITE_RUNTIME_FETCH" not in str(replay_payload)


def test_dashboard_runtime_historical_fetch_claims_removed_from_user_facing_assets():
    from pathlib import Path

    forbidden_phrases = [
        "dashboard will fetch kite historical candles at runtime",
        "fetched from kite historical_data at runtime",
        "dashboard replay pages fetch kite historical_data at runtime",
        "missing 1-minute candles are fetched from kite historical_data at runtime",
    ]
    files = [
        Path("config/app_config.yaml"),
        Path("dashboard_check.js"),
        Path("dashboard_v22.js"),
        Path("optionedge_ai/realtime_dashboard/html_page.py"),
        Path("optionedge_ai/backtesting/datewise_replay_service.py"),
    ]
    for path in files:
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8", errors="ignore").lower()
        for phrase in forbidden_phrases:
            assert phrase not in text, f"Forbidden runtime-fetch claim remains in {path}: {phrase}"


def test_dashboard_service_does_not_precreate_historical_fetcher(tmp_path):
    from optionedge_ai.realtime_dashboard.data_service import RealtimeDashboardDataService

    svc = RealtimeDashboardDataService(
        db_url=f"sqlite:///{tmp_path / 'x.db'}",
        csv_base_path=str(tmp_path / "logs"),
        dashboard_config={"historical_data_dir": str(tmp_path / "historical")},
    )
    assert getattr(svc, "historical_fetcher", "not-none") is None
