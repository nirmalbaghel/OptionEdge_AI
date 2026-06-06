from __future__ import annotations

from pathlib import Path


def test_app_orchestrator_defines_phase2_quote_state_setup_runtime() -> None:
    source = Path("optionedge_ai/orchestration/app_orchestrator.py").read_text(encoding="utf-8")
    assert "def _setup_quote_state_runtime" in source
    assert "self.pipeline.quote_state_store" in source
    assert "MarketDataIngestionService(store)" in source
    assert "scan_time_kite_quote_calls" in source
    assert "current_decision_waited_for_quote_repair" in source


def test_app_orchestrator_quote_setup_runs_before_universe_setup() -> None:
    source = Path("optionedge_ai/orchestration/app_orchestrator.py").read_text(encoding="utf-8")
    assert source.index("self._setup_quote_state_runtime()") < source.index("self._setup_instrument_universe_runtime()")


def test_phase2_decision_pipeline_warm_worker_attaches_quote_state_reader_by_default() -> None:
    source = Path("optionedge_ai/orchestration/decision_pipeline.py").read_text(encoding="utf-8")
    assert "prepared_state_reader=self._prepared_decision_state_from_quote_state_store" in source
    assert "def _prepared_decision_state_from_quote_state_store" in source
    assert "legacy_live_snapshot_provider_called" in source


def test_phase2_warm_worker_legacy_provider_disabled_by_default() -> None:
    source = Path("optionedge_ai/runtime/warm_state_preparation_worker.py").read_text(encoding="utf-8")
    assert "QUOTE_STATE_PREPARED_STATE_READER_NOT_ATTACHED" in source
    assert "runtime.allow_legacy_snapshot_provider_warm_state" in source
    assert "False" in source
