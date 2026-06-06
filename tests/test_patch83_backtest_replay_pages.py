from datetime import datetime, timedelta
from pathlib import Path
import csv

from optionedge_ai.backtesting.datewise_replay_service import DatewiseReplayBacktestService
from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML


def _write_trend_csv(path: Path, *, bearish: bool = True) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    start = datetime(2026, 5, 29, 9, 15)
    price = 24000.0
    rows = []
    for i in range(360):
        t = start + timedelta(minutes=i)
        price += -1.4 if bearish else 1.4
        op = price + (0.5 if bearish else -0.5)
        cl = price
        rows.append({
            "date": t.isoformat(),
            "open": round(op, 2),
            "high": round(max(op, cl) + 2.0, 2),
            "low": round(min(op, cl) - 2.0, 2),
            "close": round(cl, 2),
            "volume": 1000 + i,
        })
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=["date", "open", "high", "low", "close", "volume"])
        writer.writeheader()
        writer.writerows(rows)


def test_date_backtest_payload_is_audit_ready(tmp_path: Path) -> None:
    hist = tmp_path / "historical"
    _write_trend_csv(hist / "NIFTY_2026-05-29_1m.csv")
    svc = DatewiseReplayBacktestService(str(hist), str(tmp_path / "reports"))
    payload = svc.run("NIFTY", "2026-05-29")
    assert payload["status"] == "OK"
    assert payload["decision_verdict"]["final_verdict"] in {"TRADE", "TRADE_PROXY_ONLY", "WAIT_OR_REJECT", "NO_TRADE"}
    assert payload["gate_summary"]
    assert payload["data_availability"]
    assert payload["audit_report"]
    assert payload["entry_exit_lifecycle"]


def test_backtest_replay_pro_payload_contains_candle_debugging(tmp_path: Path) -> None:
    hist = tmp_path / "historical"
    _write_trend_csv(hist / "BANKNIFTY_2026-05-29_1m.csv")
    svc = DatewiseReplayBacktestService(str(hist), str(tmp_path / "reports"))
    payload = svc.run_replay_pro("BANKNIFTY", "2026-05-29")
    assert payload["page_type"] == "BACKTEST_REPLAY_PRO"
    assert payload["replay_controls"]["next_candle"] is True
    assert payload["replay_timeline"]
    assert payload["module_gate_timeline"]
    first = payload["replay_timeline"][0]
    for key in ["time", "event", "decision", "primary_reason", "mtf_status", "option_premium_gate"]:
        assert key in first


def test_dashboard_contains_redesigned_page_contracts() -> None:
    for marker in [
        "Date Backtest",
        "Backtest Replay Pro",
        "dateBacktestGates",
        "backtestProTimeline",
        "backtestProLifecycle",
        "backtestProMissed",
        "/api/backtest-replay-pro",
    ]:
        assert marker in DASHBOARD_HTML
