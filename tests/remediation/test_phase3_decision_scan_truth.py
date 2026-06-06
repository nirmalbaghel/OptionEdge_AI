from __future__ import annotations

import json
import time
from datetime import datetime
from types import SimpleNamespace

import pytest

from optionedge_ai.contracts.enums import DecisionStatus, MarketRegime
from optionedge_ai.contracts.models import RegimeSnapshot, StrategyDecision
from optionedge_ai.orchestration.decision_scan_truth import DecisionTruth, ScanHealthTruth, attach_truth
from optionedge_ai.orchestration.scan_deadline_context import ScanDeadlineContext, ScanDeadlineExceeded


def _decision(reason="DATA_UNSAFE_BID_ASK_DEPTH_MISSING", decision_id="D1"):
    return StrategyDecision(
        timestamp=datetime.now(),
        status=DecisionStatus.NO_TRADE,
        instrument="NIFTY",
        selected_strategy=None,
        final_score=0.0,
        regime=RegimeSnapshot(
            timestamp=datetime.now(),
            primary_regime=MarketRegime.NO_TRADE,
            confidence=0.0,
            trend_score=0.0,
            range_score=0.0,
            volatility_score=0.0,
            chop_score=100.0,
            reasons=[reason],
            time_segment="DATA_UNSAFE_FAST_FAIL",
        ),
        candidates=[],
        strike_selection=None,
        risk_reward=None,
        execution_plan=None,
        reasons=[reason],
        decision_id=decision_id,
        primary_reject_reason=reason,
        rejection_stage="PRE_STRATEGY_DECISION_TRUTH",
        decision_intelligence={"fast_fail_data_unsafe": True},
    )


def test_decision_truth_reason_lock_prevents_watchdog_overwrite():
    decision = _decision()
    truth = DecisionTruth.from_decision(decision)
    attempted = truth.lock_reason("SCAN_TIMEOUT", source="WATCHDOG")
    assert attempted.trading_reason_code == "DATA_UNSAFE_BID_ASK_DEPTH_MISSING"
    assert attempted.immutable_reason_locked is True


def test_data_unsafe_and_sla_breached_can_coexist():
    decision = _decision(decision_id="D2")
    health = ScanHealthTruth.from_elapsed(
        decision_id="D2",
        symbol="NIFTY",
        elapsed_ms=9000,
        sla_threshold_ms=8000,
        watchdog_triggered=False,
        timeout_detected_stage="DECISION_SUMMARY_LOGGING",
        decision_created_before_timeout=True,
    )
    attach_truth(decision, scan_health=health)
    assert decision.decision_intelligence["decision_truth"]["trading_reason_code"] == "DATA_UNSAFE_BID_ASK_DEPTH_MISSING"
    assert decision.decision_intelligence["scan_health_truth"]["sla_status"] == "BREACHED"
    assert decision.decision_intelligence["scan_health_truth"]["timeout_breach_source"] == "ELAPSED"


def test_scan_timeout_is_scan_health_not_strategy_no_trade():
    truth = DecisionTruth.not_evaluated_due_to_timeout(
        decision_id="T1",
        symbol="BANKNIFTY",
        reason="SCAN_TIMEOUT: BANKNIFTY exceeded 8s",
        stage="SNAPSHOT_FETCH",
    )
    health = ScanHealthTruth.from_elapsed(
        decision_id="T1",
        symbol="BANKNIFTY",
        elapsed_ms=8000,
        sla_threshold_ms=8000,
        watchdog_triggered=True,
        timeout_detected_stage="SNAPSHOT_FETCH",
    )
    assert truth.decision_status == "NOT_EVALUATED_DUE_TO_TIMEOUT"
    assert truth.trading_reason_code == "INFRA_SCAN_TIMEOUT_NOT_EVALUATED"
    assert health.watchdog_triggered is True
    assert health.timeout_breach_source == "WATCHDOG"


def test_timeout_does_not_create_fake_market_regime():
    # Phase 3 contract: timeout health is NOT a market time segment.
    truth = DecisionTruth.not_evaluated_due_to_timeout(
        decision_id="T2", symbol="NIFTY", reason="SCAN_TIMEOUT", stage="SCAN_SLA_WATCHDOG"
    )
    assert truth.data_truth_status == "NOT_EVALUATED_DUE_TO_TIMEOUT"
    assert "SCAN_TIMEOUT_FAIL_CLOSED" not in json.dumps(truth.to_dict())


def test_elapsed_breach_without_watchdog_source_elapsed():
    h = ScanHealthTruth.from_elapsed(decision_id="D", symbol="NIFTY", elapsed_ms=8100, sla_threshold_ms=8000, watchdog_triggered=False)
    assert h.elapsed_breached is True
    assert h.timeout_breached is True
    assert h.timeout_breach_source == "ELAPSED"


def test_watchdog_breach_without_elapsed_source_watchdog():
    h = ScanHealthTruth.from_elapsed(decision_id="D", symbol="NIFTY", elapsed_ms=1000, sla_threshold_ms=8000, watchdog_triggered=True)
    assert h.elapsed_breached is False
    assert h.timeout_breached is True
    assert h.timeout_breach_source == "WATCHDOG"


def test_elapsed_and_watchdog_breach_source_both():
    h = ScanHealthTruth.from_elapsed(decision_id="D", symbol="NIFTY", elapsed_ms=9000, sla_threshold_ms=8000, watchdog_triggered=True)
    assert h.timeout_breach_source == "BOTH"


def test_late_decision_after_timeout_is_audit_only():
    h = ScanHealthTruth.from_elapsed(
        decision_id="D-LATE",
        symbol="NIFTY",
        elapsed_ms=9000,
        sla_threshold_ms=8000,
        watchdog_triggered=True,
        late_decision_audit_only=True,
    )
    assert h.late_decision_audit_only is True
    assert h.timeout_breach_source == "BOTH"


def test_backward_compatibility_old_reason_fields_exist():
    decision = _decision()
    attach_truth(decision)
    assert hasattr(decision, "primary_reject_reason")
    assert hasattr(decision, "rejection_stage")
    assert hasattr(decision, "selected_strategy")
    assert "decision_truth" in decision.decision_intelligence


def test_scan_health_truth_serializable():
    h = ScanHealthTruth.from_elapsed(decision_id="D", symbol="NIFTY", elapsed_ms=10, sla_threshold_ms=8000)
    json.dumps(h.to_dict())


def test_scan_deadline_context_check_raises_after_expiry():
    ctx = ScanDeadlineContext(cycle_id="C", symbol="NIFTY", deadline_monotonic=time.monotonic() - 0.001)
    with pytest.raises(ScanDeadlineExceeded):
        ctx.check("snapshot_fetch")
