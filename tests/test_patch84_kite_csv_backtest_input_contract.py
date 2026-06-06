from __future__ import annotations

import csv
from datetime import datetime, timedelta
from pathlib import Path

from optionedge_ai.backtesting.datewise_replay_service import DatewiseReplayBacktestService
from optionedge_ai.backtesting.kite_historical_data_fetcher import KiteHistoricalDataFetcher
from optionedge_ai.realtime_dashboard.data_service import RealtimeDashboardDataService
from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML


def _write_csv(path: Path, symbol: str = "NIFTY", date: str = "2026-05-29", rows: int = 120) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    start = datetime.fromisoformat(date + "T09:15:00+05:30")
    price = 24000.0 if symbol == "NIFTY" else 54800.0
    out = []
    for i in range(rows):
        t = start + timedelta(minutes=i)
        price -= 1.5
        out.append({"date": t.isoformat(), "open": price + 0.8, "high": price + 2, "low": price - 2, "close": price, "volume": 0})
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=["date", "open", "high", "low", "close", "volume"])
        writer.writeheader()
        writer.writerows(out)


def test_date_and_replay_use_primary_kite_1m_csv_contract(tmp_path: Path) -> None:
    hist = tmp_path / "historical"
    _write_csv(hist / "BANKNIFTY_2026-05-29_1m_kite.csv", symbol="BANKNIFTY")
    svc = DatewiseReplayBacktestService(str(hist), str(tmp_path / "reports"))

    payload = svc.run_replay_pro("BANKNIFTY", "2026-05-29")

    assert payload["status"] == "OK"
    assert payload["input_contract"]["expected_file"].endswith("BANKNIFTY_2026-05-29_1m_kite.csv")
    assert payload["input_contract"]["source_status"] == "FOUND"
    assert "1m_kite.csv" in payload["data_source"]
    assert payload["replay_timeline"]
    assert payload["data_availability"][0]["component"] == "Historical 1-minute Kite CSV"


def test_wrong_date_csv_is_not_silently_accepted(tmp_path: Path) -> None:
    hist = tmp_path / "historical"
    _write_csv(hist / "NIFTY_2026-05-28_1m_kite.csv", date="2026-05-28")
    svc = DatewiseReplayBacktestService(str(hist), str(tmp_path / "reports"))

    payload = svc.run("NIFTY", "2026-05-29")

    assert payload["status"] == "NO_INTRADAY_DATA"
    assert "NIFTY_2026-05-29_1m_kite.csv" in payload["input_contract"]["expected_file"]


class _FakeSettings:
    def get(self, key, default=None):
        return {"broker.api_key": "x", "broker.access_token": "y"}.get(key, default)


class _FakeKite:
    def quote(self, keys):
        return {"NSE:NIFTY 50": {"instrument_token": 256265}}

    def historical_data(self, token, from_dt, to_dt, interval, continuous=False, oi=False):
        rows = []
        price = 24000.0
        for i in range(60):
            t = from_dt + timedelta(minutes=i)
            price -= 1
            r = {"date": t, "open": price + 1, "high": price + 2, "low": price - 2, "close": price, "volume": 0}
            if oi:
                r["oi"] = 1000
            rows.append(r)
        return rows


def test_kite_fetcher_writes_primary_1m_kite_file_and_legacy_alias(tmp_path: Path) -> None:
    fetcher = KiteHistoricalDataFetcher(_FakeSettings(), base_dir=str(tmp_path / "historical"))
    fetcher._kite = _FakeKite()

    result = fetcher.fetch_index_1m_candles("NIFTY", "2026-05-29")

    assert result.status == "OK"
    assert result.file_path.endswith("NIFTY_2026-05-29_1m_kite.csv")
    assert (tmp_path / "historical" / "NIFTY_2026-05-29_1m_kite.csv").exists()
    assert (tmp_path / "historical" / "NIFTY_2026-05-29_1m.csv").exists()


def test_dashboard_service_reports_backtest_input_status(tmp_path: Path) -> None:
    hist = tmp_path / "historical"
    _write_csv(hist / "NIFTY_2026-05-29_1m_kite.csv")
    svc = RealtimeDashboardDataService(
        db_url=f"sqlite:///{tmp_path / 'x.db'}",
        csv_base_path=str(tmp_path / "logs"),
        dashboard_config={"historical_data_dir": str(hist)},
    )

    status = svc.backtest_input_status_payload("NIFTY", "2026-05-29")

    assert status["status"] == "FOUND"
    assert status["rows"] == 120
    assert status["input_contract"] == "selected symbol + selected date + matching 1m Kite candle CSV"


def test_dashboard_contains_kite_csv_input_controls() -> None:
    for marker in [
        "Kite 1m CSV",
        "Check Local Kite Data Status",
        "Primary input contract",
        "/api/backtest-source-data",
        "selected symbol + selected date + matching 1m Kite candle CSV",
    ]:
        assert marker in DASHBOARD_HTML


def test_dashboard_source_data_status_does_not_fetch_historical_data(tmp_path: Path) -> None:
    class ExplodingFetcher:
        def fetch_index_1m_candles(self, instrument, date):
            raise AssertionError("dashboard must not fetch historical Kite data")

        def fetch_option_premiums(self, instrument, date):
            raise AssertionError("dashboard must not fetch option premium history")

    svc = RealtimeDashboardDataService(
        db_url=f"sqlite:///{tmp_path / 'x.db'}",
        csv_base_path=str(tmp_path / "logs"),
        dashboard_config={"historical_data_dir": str(tmp_path / "historical")},
    )
    svc.historical_fetcher = ExplodingFetcher()

    index_payload = svc.backtest_source_data_payload("NIFTY", "2026-05-29")
    option_payload = svc.option_replay_source_data_payload("NIFTY", "2026-05-29")

    assert index_payload["status"] == "DASHBOARD_FETCH_DISABLED"
    assert index_payload["safety_policy"] == "NO_HISTORICAL_FETCH_FROM_DASHBOARD_API"
    assert option_payload["status"] == "DASHBOARD_FETCH_DISABLED"
    assert option_payload["safety_policy"] == "NO_HISTORICAL_FETCH_FROM_DASHBOARD_API"
