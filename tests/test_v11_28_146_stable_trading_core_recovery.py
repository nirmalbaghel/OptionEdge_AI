from __future__ import annotations

import importlib
import json
from pathlib import Path
from types import SimpleNamespace

import yaml

from optionedge_ai.core.decision_envelope import (
    apply_decision_health_envelope,
    build_decision_health_envelope,
)
from optionedge_ai.core.scan_status import (
    SafetyStatus,
    SideEffectStatus,
    TradingCoreStatus,
)


def test_import_smoke_new_core_modules():
    for module_name in [
        "optionedge_ai.core.scan_status",
        "optionedge_ai.core.decision_envelope",
    ]:
        importlib.import_module(module_name)


def test_side_effect_timeout_does_not_mark_trading_core_timeout():
    envelope = build_decision_health_envelope(
        decision_status="NO_TRADE",
        primary_reject_reason="MARKET_REGIME_NO_TRADE",
        rejection_stage="NORMAL_MARKET_REJECTION",
        elapsed_ms_total=6100,
        trading_core_budget_ms=5000,
        sla_threshold_ms=8000,
        watchdog_triggered=True,
        elapsed_breached=True,
        timeout_visible_stage="post_decision_logging_enqueue",
        stage_timings_ms={"snapshot_fetch": 1200, "risk_approval": 200, "post_decision_logging_enqueue": 4700},
        decision_created_before_timeout=True,
    )
    assert envelope.trading_core_status == TradingCoreStatus.TRADING_CORE_OK.value
    assert envelope.side_effect_status == SideEffectStatus.SIDE_EFFECT_DELAYED.value
    assert envelope.side_effect_timeout is True
    assert envelope.trading_core_timeout is False


def test_side_effect_scan_timeout_reason_after_decision_is_not_system_failure():
    envelope = build_decision_health_envelope(
        decision_status="NO_TRADE",
        primary_reject_reason="SCAN_TIMEOUT: NIFTY exceeded after decision at stage post_decision_logging_enqueue",
        rejection_stage="SCAN_SLA_WATCHDOG",
        elapsed_ms_total=8200,
        trading_core_budget_ms=5000,
        sla_threshold_ms=8000,
        watchdog_triggered=True,
        elapsed_breached=True,
        timeout_visible_stage="post_decision_logging_enqueue",
        stage_timings_ms={},
        decision_created_before_timeout=True,
    )
    assert envelope.side_effect_timeout is True
    assert envelope.trading_core_timeout is False
    assert envelope.trading_core_status == TradingCoreStatus.TRADING_CORE_OK.value
    assert envelope.safety_status == SafetyStatus.PASSED.value


def test_recovery_log_write_timeout_is_side_effect_after_decision():
    envelope = build_decision_health_envelope(
        decision_status="NO_TRADE",
        primary_reject_reason="SCAN_TIMEOUT: NIFTY exceeded after decision at RECOVERY_LOG_WRITE",
        rejection_stage="SCAN_SLA_WATCHDOG",
        elapsed_ms_total=8100,
        trading_core_budget_ms=5000,
        sla_threshold_ms=8000,
        watchdog_triggered=True,
        elapsed_breached=True,
        timeout_visible_stage="RECOVERY_LOG_WRITE",
        stage_timings_ms={"RECOVERY_LOG_WRITE_in_progress_ms": 8100},
        decision_created_before_timeout=True,
    )
    assert envelope.side_effect_timeout is True
    assert envelope.timeout_classification_layer == "SIDE_EFFECT"
    assert envelope.trading_core_timeout is False


def test_timeout_decision_id_alone_is_not_materialized_decision():
    from optionedge_ai.orchestration.app_orchestrator import AppOrchestrator

    orch = object.__new__(AppOrchestrator)
    assert AppOrchestrator._decision_materialized_before_timeout(
        orch,
        "snapshot_fetch",
        {"decision_id": "DEC-PIPELINE-STARTED", "completed_stages": []},
    ) is False
    assert AppOrchestrator._decision_materialized_before_timeout(
        orch,
        "POST_DECISION_SUMMARY_QUEUE",
        {"decision_id": "DEC-REAL", "completed_stages": ["snapshot_fetch"]},
    ) is True


def test_scan_performance_record_does_not_treat_synthetic_timeout_id_as_real_decision():
    from optionedge_ai.orchestration.app_orchestrator import AppOrchestrator
    from optionedge_ai.orchestration.scan_deadline_context import ScanDeadlineExceeded

    orch = object.__new__(AppOrchestrator)
    timeout_result = SimpleNamespace(
        decision_id="DEC-PIPELINE-EXCEPTION-1",
        primary_reject_reason="SCAN_DEADLINE_EXCEEDED: NIFTY stage strategy_score exhausted scan deadline",
        decision_truth={"decision_completed": False},
    )
    assert orch._scan_exception_classification(ScanDeadlineExceeded("strategy_score", 0.0)) == "SCAN_DEADLINE_EXCEEDED"
    assert orch._scan_record_decision_created_before_timeout(
        timeout_result,
        timeout_stage="strategy_score",
        decision_intel={"scan_deadline_exceeded": True, "decision_created_before_timeout": False},
    ) is False


def test_advanced_layer_timeout_is_non_blocking_classified():
    envelope = build_decision_health_envelope(
        decision_status="NO_TRADE",
        primary_reject_reason="MARKET_REGIME_NO_TRADE",
        rejection_stage="MARKET_VIEW_REJECTION",
        elapsed_ms_total=5500,
        trading_core_budget_ms=5000,
        sla_threshold_ms=8000,
        watchdog_triggered=True,
        elapsed_breached=True,
        timeout_visible_stage="professional_context",
        stage_timings_ms={"snapshot_fetch": 900, "professional_context": 4200},
        decision_created_before_timeout=True,
    )
    assert envelope.advanced_timeout is True
    assert envelope.trading_core_timeout is False
    assert envelope.trading_core_status == TradingCoreStatus.TRADING_CORE_OK.value


def test_snapshot_provider_mtf_timeout_is_advanced_not_trading_core_when_decision_exists():
    envelope = build_decision_health_envelope(
        decision_status="NO_TRADE",
        primary_reject_reason="ENTRY_TIMING_DEGRADED",
        rejection_stage="ENTRY_TIMING_GATE",
        elapsed_ms_total=6200,
        trading_core_budget_ms=5000,
        sla_threshold_ms=8000,
        watchdog_triggered=True,
        elapsed_breached=False,
        timeout_visible_stage="snapshot_provider.mtf_historical_fetch_ms",
        stage_timings_ms={
            "snapshot_provider.index_quote_ms": 400,
            "snapshot_provider.raw_option_rows_build_ms": 600,
            "snapshot_provider.mtf_historical_fetch_ms": 5200,
        },
        decision_created_before_timeout=True,
    )
    assert envelope.advanced_timeout is True
    assert envelope.timeout_classification_layer == "ADVANCED_LAYER"
    assert envelope.trading_core_timeout is False
    assert envelope.trading_core_status == TradingCoreStatus.TRADING_CORE_OK.value


def test_trading_core_timeout_blocks_trade():
    envelope = build_decision_health_envelope(
        decision_status="NO_TRADE",
        primary_reject_reason="SCAN_TIMEOUT: NIFTY symbol scan exceeded 8.0s at stage snapshot_fetch",
        rejection_stage="SCAN_SLA_WATCHDOG",
        elapsed_ms_total=8000,
        trading_core_budget_ms=5000,
        sla_threshold_ms=8000,
        watchdog_triggered=True,
        elapsed_breached=True,
        timeout_visible_stage="snapshot_fetch",
        stage_timings_ms={"snapshot_fetch": 6500},
        decision_created_before_timeout=False,
    )
    assert envelope.trading_core_status == TradingCoreStatus.TRADING_CORE_TIMEOUT.value
    assert envelope.safety_status == SafetyStatus.SYSTEM_READINESS_FAILURE.value
    assert envelope.trade_eligibility_status == "TRADE_BLOCKED_OR_NOT_APPROVED"
    assert envelope.timeout_real_root_stage == "snapshot_fetch"


def test_infrastructure_failure_not_normal_no_trade():
    envelope = build_decision_health_envelope(
        decision_status="NO_TRADE",
        primary_reject_reason="PIPELINE_STAGE_EXCEPTION: ImportError('missing module')",
        rejection_stage="PIPELINE_STAGE_EXCEPTION",
        elapsed_ms_total=100,
        trading_core_budget_ms=5000,
        sla_threshold_ms=8000,
        watchdog_triggered=False,
        elapsed_breached=False,
        stage_timings_ms={},
        decision_created_before_timeout=False,
    )
    assert envelope.safety_status == SafetyStatus.SYSTEM_READINESS_FAILURE.value
    assert envelope.trading_core_status == TradingCoreStatus.TRADING_CORE_BLOCKED.value


def test_data_failure_not_normal_no_trade():
    envelope = build_decision_health_envelope(
        decision_status="NO_TRADE",
        primary_reject_reason="DATA_UNSAFE: Stale option quote rows detected: 1",
        rejection_stage="PRE_STRATEGY_DECISION_TRUTH",
        elapsed_ms_total=1200,
        trading_core_budget_ms=5000,
        sla_threshold_ms=8000,
        stage_timings_ms={"snapshot_fetch": 1000},
        decision_created_before_timeout=True,
    )
    assert envelope.safety_status == SafetyStatus.DATA_READINESS_FAILURE.value
    assert envelope.blocking_layer == "DATA_READINESS"


def test_apply_decision_health_envelope_attaches_required_fields():
    decision = SimpleNamespace(decision_intelligence={})
    envelope = build_decision_health_envelope(
        decision_status="APPROVED",
        primary_reject_reason="",
        rejection_stage="",
        final_action="EXECUTE",
        elapsed_ms_total=2200,
        trading_core_budget_ms=5000,
        sla_threshold_ms=8000,
        stage_timings_ms={"snapshot_fetch": 800, "risk_approval": 200},
        decision_created_before_timeout=True,
    )
    apply_decision_health_envelope(decision, envelope)
    intel = decision.decision_intelligence
    assert intel["trading_core_status"] == TradingCoreStatus.TRADING_CORE_OK.value
    assert intel["trading_core_envelope"]["trade_eligible"] is True
    assert "scan_decision_health_envelope" in intel


def test_config_yaml_parse_and_phase1_keys_present():
    data = yaml.safe_load(Path("config/app_config.yaml").read_text())
    assert data["runtime"]["stable_trading_core_enabled"] is True
    assert data["trading_core"]["preserve_real_decision_on_watchdog"] is True
    assert data["side_effects"]["never_block_trading_core"] is True


def test_launch_json_valid_and_profiles_preserved():
    data = json.loads(Path(".vscode/launch.json").read_text())
    names = {cfg.get("name") for cfg in data.get("configurations", [])}
    assert "OptionEdge_AI - Admin Direct Continuous Paper + Dashboard" in names
    # Phase 1 deliberately preserves launch.json byte-for-byte because existing governance tests pin its hash.


def test_app_orchestrator_import_no_circular_import():
    importlib.import_module("optionedge_ai.orchestration.app_orchestrator")
    importlib.import_module("optionedge_ai.main")
