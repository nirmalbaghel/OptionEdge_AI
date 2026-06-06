from __future__ import annotations

import json
import re
import time
from pathlib import Path

from optionedge_ai.orchestration.decision_scan_truth import DecisionTruth, ScanHealthTruth
from optionedge_ai.orchestration.post_decision_event_bus import DecisionLifecycleEvent, PostDecisionEventBus


def _truth(reason="DATA_UNSAFE_BID_ASK_DEPTH_MISSING"):
    return DecisionTruth(
        decision_id="D-P4",
        symbol="NIFTY",
        decision_status="NO_TRADE",
        trading_reason_code=reason,
        primary_reject_reason=reason,
        rejection_stage="PRE_STRATEGY_DECISION_TRUTH",
    )


def _health():
    return ScanHealthTruth.from_elapsed(
        decision_id="D-P4",
        symbol="NIFTY",
        elapsed_ms=9000,
        sla_threshold_ms=8000,
        watchdog_triggered=False,
        timeout_detected_stage="DECISION_SUMMARY_LOGGING",
        decision_created_before_timeout=True,
    )


def _event(event_type="DATA_UNSAFE_DECISION", alert_allowed=True):
    return DecisionLifecycleEvent.create(
        decision_id="D-P4",
        cycle_id="C1",
        symbol="NIFTY",
        event_type=event_type,
        decision_truth=_truth().to_dict(),
        scan_health_truth=_health().to_dict(),
        decision_summary_payload={"decision_id": "D-P4", "primary_reject_reason": "DATA_UNSAFE_BID_ASK_DEPTH_MISSING"},
        alert_payload_hint={"message": "No trade", "category": "TRADE_DECISION_NO_TRADE"},
        alert_allowed=alert_allowed,
    )


def test_post_decision_event_bus_try_enqueue_is_non_blocking():
    processed = []
    bus = PostDecisionEventBus(handler=lambda e: processed.append(e.event_id), max_queue_size=2, enqueue_timeout_ms=5)
    result = bus.try_enqueue(_event(), timeout_ms=5)
    assert result.accepted is True
    assert result.enqueue_elapsed_ms <= 50
    assert result.event_id
    bus.stop(500)
    assert processed


def test_post_decision_event_bus_backpressure_does_not_change_decision_truth():
    original = _truth()
    bus = PostDecisionEventBus(handler=lambda e: time.sleep(0.2), max_queue_size=1, enqueue_timeout_ms=1, auto_start=False)
    first = bus.try_enqueue(_event(), timeout_ms=1)
    second = bus.try_enqueue(_event(), timeout_ms=1)
    assert first.accepted is True
    assert second.accepted is False
    assert second.backpressure is True
    assert original.trading_reason_code == "DATA_UNSAFE_BID_ASK_DEPTH_MISSING"
    bus.stop(100)


def test_event_payload_serializable():
    event = _event("NO_TRADE_DECISION")
    encoded = json.dumps(event.to_dict(), default=str)
    assert "NO_TRADE_DECISION" in encoded
    assert "DecisionTruth" not in encoded


def test_late_decision_creates_audit_only_event_shape():
    event = DecisionLifecycleEvent.create(
        decision_id="D-LATE",
        cycle_id="C1",
        symbol="BANKNIFTY",
        event_type="LATE_DECISION_AUDIT_ONLY",
        decision_truth=_truth().to_dict(),
        scan_health_truth=_health().to_dict(),
        late_decision_audit_only=True,
        alert_allowed=False,
    )
    assert event.event_type == "LATE_DECISION_AUDIT_ONLY"
    assert event.late_decision_audit_only is True
    assert event.alert_allowed is False


def test_timeout_path_event_shape_contains_scan_health():
    event = _event("TIMEOUT_SCAN_HEALTH", alert_allowed=False)
    assert event.event_type == "TIMEOUT_SCAN_HEALTH"
    assert event.scan_health_truth["timeout_breach_source"] == "ELAPSED"
    assert event.alert_allowed is False


def test_worker_exception_is_captured_not_raised_to_scanner():
    def bad_handler(_):
        raise RuntimeError("sink failed")
    bus = PostDecisionEventBus(handler=bad_handler, max_queue_size=2, enqueue_timeout_ms=5)
    result = bus.try_enqueue(_event(), timeout_ms=5)
    assert result.accepted is True
    bus.drain(500)
    metrics = bus.metrics()
    bus.stop(500)
    assert metrics["post_decision_event_worker_failed"] >= 1
    assert "sink failed" in metrics["post_decision_worker_last_error"]


def test_bus_stop_and_drain_are_safe():
    processed = []
    bus = PostDecisionEventBus(handler=lambda e: processed.append(e.event_id), max_queue_size=5, enqueue_timeout_ms=5)
    bus.try_enqueue(_event(), timeout_ms=5)
    assert bus.drain(500) is True
    bus.stop(500)
    assert processed


def test_observability_backpressure_event_serializable():
    event = DecisionLifecycleEvent.create(
        decision_id="D-BP",
        cycle_id="C1",
        symbol="NIFTY",
        event_type="OBSERVABILITY_BACKPRESSURE",
        decision_truth=_truth().to_dict(),
        scan_health_truth=_health().to_dict(),
        observability_payload={"reason": "POST_DECISION_QUEUE_BACKPRESSURE"},
        alert_allowed=False,
    )
    assert json.loads(json.dumps(event.to_dict()))["event_type"] == "OBSERVABILITY_BACKPRESSURE"


def test_no_pretty_flush_in_hot_path_for_post_decision_event():
    text = Path("optionedge_ai/orchestration/app_orchestrator.py").read_text()
    for fn in ["_log_data_unsafe_fast_fail_decision", "_enqueue_no_execution_post_decision", "_enqueue_post_decision_lifecycle_event"]:
        start = text.index(f"    def {fn}")
        end = text.find("\n    def ", start + 1)
        block = text[start:end if end != -1 else len(text)]
        assert "print(" not in block
        assert "flush=True" not in block


def test_vscode_launch_json_preserved():
    data = json.loads(Path(".vscode/launch.json").read_text())
    names = {c.get("name") for c in data.get("configurations", [])}
    required = {
        "OptionEdge_AI - Admin Direct Continuous Paper + Dashboard",
        "OptionEdge_AI - Continuous Paper + Browser Dashboard",
        "OptionEdge_AI - Continuous Paper Mode",
        "OptionEdge_AI - Once",
        "OptionEdge_AI - Test Alert",
        "OptionEdge_AI - Validation Dashboard",
        "OptionEdge_AI - Browser Dashboard Server",
        "OptionEdge_AI - Restricted Live Dry Run",
        "OptionEdge_AI - Refresh Zerodha Instruments",
        "OptionEdge_AI - Refresh External Context",
    }
    assert required.issubset(names)


def test_no_timeout_threshold_increase():
    text = Path("config/app_config.yaml").read_text() if Path("config/app_config.yaml").exists() else ""
    assert not re.search(r"max_symbol_scan_seconds\s*:\s*(9|[1-9][0-9]+)", text)
