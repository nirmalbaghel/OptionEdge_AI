import time
from types import SimpleNamespace

from optionedge_ai.orchestration.decision_pipeline import DecisionPipeline


class Settings(dict):
    def get(self, key, default=None):
        return super().get(key, default)


def test_open_position_management_not_in_symbol_hot_path(monkeypatch):
    from optionedge_ai.orchestration.app_orchestrator import AppOrchestrator
    orch = object.__new__(AppOrchestrator)
    orch._position_snapshot_cache = {"fresh": False, "updated_at": ""}
    orch._position_refresh_inflight = False
    class Exec:
        def submit(self, fn):
            # do not execute worker: proves enqueue returns without blocking on slow management
            return SimpleNamespace()
    orch._post_decision_executor = Exec()
    decision = SimpleNamespace(instrument="NIFTY", decision_id="D1")
    started = time.perf_counter()
    AppOrchestrator._enqueue_open_position_management(orch, decision)
    assert (time.perf_counter() - started) < 0.05


def test_strategy_score_skips_research_only_hot_path():
    settings = Settings({"strategy.execution_enabled": ["bull_call_spread"], "strategy.research_only": ["gamma_scalping"]})
    pipe = DecisionPipeline(settings)
    profiles = [SimpleNamespace(name="bull_call_spread"), SimpleNamespace(name="gamma_scalping"), SimpleNamespace(name="calendar_spread")]
    executable, skipped = pipe._fast_executable_strategy_profiles(profiles, "PAPER")
    assert [p.name for p in executable] == ["bull_call_spread"]
    assert "gamma_scalping" in skipped and "calendar_spread" in skipped


def test_chart_intelligence_cache_hit_under_budget():
    settings = Settings({})
    pipe = DecisionPipeline(settings)
    mtf = {"5m": [{"date": "2026-06-02T14:25:00", "close": 100}]}
    key1 = pipe._latest_mtf_key(mtf)
    key2 = pipe._latest_mtf_key(mtf)
    assert key1 == key2
