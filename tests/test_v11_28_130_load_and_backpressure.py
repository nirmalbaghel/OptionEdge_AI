import time
from optionedge_ai.data.live_snapshot_provider import LiveSnapshotProvider


class DummySettings:
    def __init__(self, data=None):
        self.data = data or {}
    def get(self, key, default=None):
        return self.data.get(key, default)


class SlowKite:
    def historical_data(self, *args, **kwargs):
        time.sleep(2.0)
        return []


def test_market_fast_mtf_historical_fetch_is_bounded():
    provider = LiveSnapshotProvider(DummySettings({
        "performance.market_fast_mode": True,
        "performance.console_stage_trace_enabled": False,
        "performance.historical_data_timeout_seconds": 0.05,
        "performance.historical_data_total_budget_seconds": 0.12,
        "performance.market_fast_mtf_timeframes": ["1m", "5m", "15m"],
        "performance.market_fast_max_mtf_timeframes": 3,
        "chart_intelligence.min_candles": 20,
    }), broker=None)
    started = time.perf_counter()
    out = provider._build_mtf_from_kite(SlowKite(), {"instrument_token": 123}, "NIFTY")
    elapsed = time.perf_counter() - started
    assert out == {}
    assert elapsed < 0.8
