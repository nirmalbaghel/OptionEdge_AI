from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from types import SimpleNamespace

from optionedge_ai.config.settings import Settings
from optionedge_ai.data.live_snapshot_provider import LiveSnapshotProvider
from optionedge_ai.orchestration.app_orchestrator import AppOrchestrator


@dataclass
class DummyDecision:
    instrument: str
    status: str = "NO_TRADE"
    primary_reject_reason: str = "TEST"
    decision_intelligence: dict | None = None


class DummyLogs:
    def __init__(self):
        self.rows = []
    def log(self, category, row):
        self.rows.append((category, row))


def _minimal_orchestrator(settings: Settings, sleep_by_symbol: dict[str, float]) -> AppOrchestrator:
    app = AppOrchestrator.__new__(AppOrchestrator)
    app.settings = settings
    app.logs = DummyLogs()
    app._active_symbol_stage = {}
    def run_once(instrument=None):
        app._active_symbol_stage[str(instrument)] = "MOCK_RUN_ONCE_SLEEP"
        time.sleep(float(sleep_by_symbol.get(str(instrument), 0.0)))
        return DummyDecision(str(instrument), decision_intelligence={"snapshot_stage_timings_ms": {"mock_ms": sleep_by_symbol.get(str(instrument), 0)*1000}})
    def timeout_decision(instrument, max_seconds, active_stage, diagnostics):
        return DummyDecision(str(instrument), primary_reject_reason=f"SCAN_TIMEOUT:{active_stage}", decision_intelligence={"scan_timeout": True, "data_quality_diagnostics": {"scan_timeout": diagnostics}})
    app.run_once = run_once
    app._timeout_decision = timeout_decision
    return app


def test_symbol_scans_run_in_parallel_not_sequential():
    settings = Settings({
        "instruments": {"enabled": ["NIFTY", "BANKNIFTY"], "default": "NIFTY"},
        "runtime": {
            "parallel_symbol_scan_enabled": True,
            "parallel_symbol_scan_workers": 2,
            "max_symbol_scan_seconds": 2,
            "warn_symbol_scan_seconds": 0.2,
            "max_cycle_scan_seconds": 3,
            "enforce_symbol_scan_timeout": True,
            "console_scan_verbosity": "quiet",
            "print_symbol_scan_completed": False,
        },
    })
    app = _minimal_orchestrator(settings, {"NIFTY": 0.35, "BANKNIFTY": 0.35})
    started = time.perf_counter()
    result = app.run_cycle()
    elapsed = time.perf_counter() - started
    assert len(result) == 2
    assert elapsed < 0.65, f"parallel scan regressed to sequential execution: {elapsed:.3f}s"


def test_symbol_timeout_returns_diagnostic_without_waiting_for_stuck_symbol():
    settings = Settings({
        "instruments": {"enabled": ["NIFTY", "BANKNIFTY"], "default": "NIFTY"},
        "runtime": {
            "parallel_symbol_scan_enabled": True,
            "parallel_symbol_scan_workers": 2,
            "max_symbol_scan_seconds": 0.25,
            "warn_symbol_scan_seconds": 0.1,
            "max_cycle_scan_seconds": 1,
            "enforce_symbol_scan_timeout": True,
            "console_scan_verbosity": "quiet",
            "print_symbol_scan_completed": False,
        },
    })
    app = _minimal_orchestrator(settings, {"NIFTY": 0.05, "BANKNIFTY": 1.0})
    started = time.perf_counter()
    result = app.run_cycle()
    elapsed = time.perf_counter() - started
    assert elapsed < 0.7, f"watchdog waited too long: {elapsed:.3f}s"
    timeout_rows = [r for c, r in app.logs.rows if c == "scan_performance" and r.get("status") == "SYMBOL_SCAN_TIMEOUT_BREACHED"]
    assert timeout_rows, "expected timeout diagnostic row"
    assert any("MOCK_RUN_ONCE_SLEEP" in str(r.get("active_stage")) for r in timeout_rows)


def test_kite_timestamp_timezone_normalization_uses_market_local_time():
    settings = Settings({"runtime": {"market_timezone": "Asia/Kolkata"}, "data": {"allow_last_trade_time_as_quote_timestamp": False}})
    provider = LiveSnapshotProvider(settings, broker=None)
    # Kite may return aware timestamps.  The provider must convert to market-local
    # naive time before age calculations to avoid a false 5.5-hour stale age.
    now_ist = datetime.now().astimezone(provider._market_tz()).replace(microsecond=0)
    aware = now_ist.replace(tzinfo=provider._market_tz())
    dt = provider._parse_kite_time(aware)
    assert dt is not None
    assert abs((provider._now_market_naive() - dt).total_seconds()) < 5


def test_kite_timestamp_field_has_priority_over_last_trade_time():
    settings = Settings({"runtime": {"market_timezone": "Asia/Kolkata"}, "data": {"allow_last_trade_time_as_quote_timestamp": False}})
    provider = LiveSnapshotProvider(settings, broker=None)
    now = provider._now_market_naive().replace(microsecond=0)
    old = now - timedelta(minutes=45)
    quote = {"timestamp": now, "last_trade_time": old, "last_price": 100, "depth": {"buy": [{"price": 99}], "sell": [{"price": 101}]}}
    dt, source = provider._trusted_quote_timestamp(quote, received_at=now)
    assert source == "timestamp"
    assert dt == now
    assert provider._quote_age_seconds(quote, received_at=now) < 5
