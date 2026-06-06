from __future__ import annotations

import time
from optionedge_ai.data.live_snapshot_provider import LiveSnapshotProvider


class _Settings:
    def __init__(self, values=None):
        self.values = values or {}
    def get(self, key, default=None):
        return self.values.get(key, default)


class _SlowOneMinuteKite:
    def __init__(self):
        self.calls = []
    def historical_data(self, token, from_dt, now, interval, *args):
        self.calls.append(interval)
        if interval == "minute":
            time.sleep(0.05)
            return []
        return [
            {"date": f"2026-06-02 09:{i:02d}:00", "open": 1, "high": 2, "low": 1, "close": 1.5, "volume": 100}
            for i in range(30)
        ]


class _Deadline:
    def __init__(self, remaining_ms):
        self._remaining_ms = remaining_ms
    def remaining_ms(self):
        return self._remaining_ms


def test_snapshot_fetch_degrades_slow_mtf_without_blocking():
    settings = _Settings({
        "performance.market_fast_mode": True,
        "performance.market_fast_skip_1m_historical_hot_path": True,
        "performance.market_fast_mtf_timeframes": ["1m", "5m"],
        "performance.market_fast_max_mtf_timeframes": 2,
        "performance.historical_data_timeout_seconds": 0.01,
        "chart_intelligence.min_candles": 20,
    })
    provider = LiveSnapshotProvider(settings)
    kite = _SlowOneMinuteKite()
    started = time.perf_counter()
    out = provider._build_mtf_from_kite(kite, {"instrument_token": 123}, "NIFTY")
    elapsed_ms = (time.perf_counter() - started) * 1000
    assert "minute" not in kite.calls
    assert "5minute" in kite.calls
    assert "5m" in out
    assert elapsed_ms < 500


def test_snapshot_fetch_skips_mtf_when_scan_budget_is_low():
    settings = _Settings({
        "performance.market_fast_mode": True,
        "performance.market_fast_mtf_timeframes": ["5m"],
        "performance.market_fast_max_mtf_timeframes": 1,
        "performance.historical_data_timeout_seconds": 0.8,
        "performance.mtf_min_remaining_scan_budget_ms": 2200,
        "chart_intelligence.min_candles": 20,
    })
    provider = LiveSnapshotProvider(settings)
    kite = _SlowOneMinuteKite()

    out = provider._build_mtf_from_kite(kite, {"instrument_token": 123}, "NIFTY", deadline_context=_Deadline(1200))

    assert out == {}
    assert kite.calls == []
    assert any(row.get("reason") == "SCAN_BUDGET_GUARD_SKIP" for row in provider._last_mtf_degraded)


def test_snapshot_provider_substage_timings_present():
    provider = LiveSnapshotProvider(_Settings())
    timings = {}
    start = time.perf_counter()
    provider._time_block(timings, "snapshot_provider.raw_option_rows_build_ms", start)
    assert "snapshot_provider.raw_option_rows_build_ms" in timings
