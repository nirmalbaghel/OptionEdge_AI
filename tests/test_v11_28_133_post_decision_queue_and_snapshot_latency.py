from __future__ import annotations

import time
from datetime import datetime

from optionedge_ai.orchestration.app_orchestrator import AppOrchestrator
from optionedge_ai.contracts.enums import DecisionStatus, MarketRegime
from optionedge_ai.contracts.models import StrategyDecision, RegimeSnapshot
from optionedge_ai.data.live_snapshot_provider import LiveSnapshotProvider


class _Settings:
    def __init__(self, values=None):
        self.values = values or {}
    def get(self, key, default=None):
        return self.values.get(key, default)


class _RaisingSubmitExecutor:
    def submit(self, fn):
        raise RuntimeError("queue full")


class _Logs:
    def __init__(self):
        self.rows = []
    def log(self, category, payload):
        self.rows.append((category, payload))


def _decision():
    return StrategyDecision(
        timestamp=datetime.now(),
        status=DecisionStatus.NO_TRADE,
        instrument="NIFTY",
        selected_strategy=None,
        final_score=0.0,
        regime=RegimeSnapshot(datetime.now(), MarketRegime.NO_TRADE, 0.0, 0.0, 0.0, 0.0, 0.0),
        candidates=[],
        strike_selection=None,
        risk_reward=None,
        execution_plan=None,
        reasons=["NO_TRADE_TEST"],
        decision_id="DEC-TEST",
        primary_reject_reason="NO_TRADE_TEST",
    )


def test_post_decision_no_execution_queue_method_exists():
    assert hasattr(AppOrchestrator, "_enqueue_no_execution_post_decision")


def test_post_decision_queue_failure_does_not_raise_or_become_scan_timeout():
    app = AppOrchestrator.__new__(AppOrchestrator)
    app._post_decision_executor = _RaisingSubmitExecutor()
    app.logs = _Logs()
    decision = _decision()
    # Must not raise even when queue submit itself fails.
    app._enqueue_no_execution_post_decision(decision, {"decision_id": "DEC-TEST", "trade_id": "NO_TRADE"})
    assert any(row[0] == "system_health" and row[1].get("status") == "POST_DECISION_QUEUE_ENQUEUE_FAILED" for row in app.logs.rows)
    assert decision.status == DecisionStatus.NO_TRADE


class _FakeKite:
    def __init__(self):
        self.calls = 0
    def historical_data(self, *args, **kwargs):
        self.calls += 1
        time.sleep(0.03)
        # Enough real-looking candle rows; no fake trading assertion is made here,
        # this is a unit-test harness for cache/cooldown behavior only.
        return [
            {"date": f"2026-06-02 09:{i:02d}:00", "open": 1, "high": 2, "low": 1, "close": 1.5, "volume": 100}
            for i in range(30)
        ]


def test_mtf_historical_fetch_cache_hit_reduces_repeated_fetch_calls():
    settings = _Settings({
        "performance.market_fast_mode": True,
        "performance.console_stage_trace_enabled": False,
        "performance.historical_data_timeout_seconds": 0.2,
        "performance.historical_data_cache_ttl_seconds": 120,
        "performance.market_fast_mtf_timeframes": ["5m"],
        "performance.market_fast_max_mtf_timeframes": 1,
        "chart_intelligence.min_candles": 20,
    })
    provider = LiveSnapshotProvider(settings)
    kite = _FakeKite()
    first = provider._build_mtf_from_kite(kite, {"instrument_token": 123}, "NIFTY")
    second = provider._build_mtf_from_kite(kite, {"instrument_token": 123}, "NIFTY")
    assert "5m" in first and "5m" in second
    assert kite.calls == 1


class _SlowKite:
    def __init__(self):
        self.calls = 0
    def historical_data(self, *args, **kwargs):
        self.calls += 1
        time.sleep(0.08)
        return []


def test_mtf_historical_fetch_cooldown_after_timeout():
    settings = _Settings({
        "performance.market_fast_mode": True,
        "performance.console_stage_trace_enabled": False,
        "performance.historical_data_timeout_seconds": 0.01,
        "performance.historical_data_failure_cooldown_seconds": 60,
        "performance.market_fast_mtf_timeframes": ["1m"],
        "performance.market_fast_max_mtf_timeframes": 1,
        "chart_intelligence.min_candles": 20,
    })
    provider = LiveSnapshotProvider(settings)
    kite = _SlowKite()
    provider._build_mtf_from_kite(kite, {"instrument_token": 456}, "NIFTY")
    provider._build_mtf_from_kite(kite, {"instrument_token": 456}, "NIFTY")
    assert kite.calls == 1
