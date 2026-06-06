from __future__ import annotations

import time
from pathlib import Path

import pytest

from optionedge_ai.contracts.enums import OptionType, OrderType, TradingMode, TransactionType
from optionedge_ai.contracts.models import EntrySignal, ExecutionPlan, OptionLeg, RiskRewardResult
from optionedge_ai.execution.execution_router import ExecutionRouter
from optionedge_ai.execution.phase7_risk_order_authority import (
    BrokerTruthStore,
    CriticalJournal,
    IdempotencyGuard,
    KillSwitchHumanOverridePolicy,
    OrderLifecycleManager,
    OrderLifecycleState,
    Phase7ExecutionGateway,
    Phase7OrderSafetyError,
    ProtectionVerifier,
)
from optionedge_ai.execution_intelligence.smart_execution_router import SmartExecutionSafetyError


def _plan(mode=TradingMode.PAPER, *, decision_id="DEC-P7-1", sl=10.0, target=25.0):
    return ExecutionPlan(
        mode=mode,
        strategy_name="bull_call_spread",
        instrument="NIFTY",
        legs=[
            OptionLeg("NIFTY", "2026-06-25", 24000, OptionType.CE, TransactionType.BUY, 50, price=100.0, tradingsymbol="NIFTY26JUN24000CE", instrument_token=101),
            OptionLeg("NIFTY", "2026-06-25", 24100, OptionType.CE, TransactionType.SELL, 50, price=70.0, tradingsymbol="NIFTY26JUN24100CE", instrument_token=102),
        ],
        order_type=OrderType.LIMIT,
        product="MIS",
        entry=EntrySignal(True, "BREAKOUT", 30.0, sl, target, None, "unit-test"),
        risk_reward=RiskRewardResult(1500.0, 750.0, 2.0, [24030.0], 0.55, 100.0, True, "OK"),
        decision_id=decision_id,
    )


class _Broker:
    def __init__(self):
        self.calls = []
    def place_order_plan(self, plan):
        self.calls.append(plan)
        return {"status": "LIVE_CALLED"}


def test_phase7_gateway_approves_paper_with_common_gates_and_journal(tmp_path):
    gw = Phase7ExecutionGateway({"phase7.critical_journal_path": str(tmp_path / "journal.jsonl")})
    result = gw.authorize_plan(_plan())
    assert result.approved is True
    assert result.paper_order_call_allowed is True
    assert result.live_order_call_allowed is False
    assert result.lifecycle_state == "ORDER_PREPARED"
    assert "ORDER_AUTHORITY_APPROVED" in result.reason_codes
    assert result.journal_id
    assert Path(tmp_path / "journal.jsonl").exists()
    health = gw.system_health_snapshot()
    assert health["paper_live_parity_status"] == "PAPER_LIVE_PARITY_OK"
    assert health["broker_truth"]["source"] == "PAPER_TRUTH_SOURCE_EXPLICIT"


def test_broker_truth_missing_blocks_live_and_no_adapter_boundary(tmp_path):
    gw = Phase7ExecutionGateway({"phase7.critical_journal_path": str(tmp_path / "journal.jsonl"), "phase7.live_trading_enabled": True, "phase7.live_dry_run_only": False})
    result = gw.authorize_plan(_plan(TradingMode.LIVE))
    assert result.approved is False
    assert "BROKER_TRUTH_MISSING" in result.reason_codes
    assert result.adapter_boundary_reached is False


def test_broker_truth_stale_blocks_order_intent(tmp_path):
    gw = Phase7ExecutionGateway({"phase7.critical_journal_path": str(tmp_path / "journal.jsonl"), "phase7.broker_truth_freshness_budget_ms": 1})
    gw.broker_truth_store.publish(symbol="NIFTY", runtime_mode="PAPER", source="paper", writer_path="paper_truth_source")
    time.sleep(0.005)
    result = gw.authorize_plan(_plan(decision_id="DEC-P7-STALE"))
    assert result.approved is False
    assert "BROKER_TRUTH_STALE" in result.reason_codes


def test_idempotency_blocks_duplicate_order_intent(tmp_path):
    idem = IdempotencyGuard()
    gw = Phase7ExecutionGateway({"phase7.critical_journal_path": str(tmp_path / "journal.jsonl")}, idempotency_guard=idem)
    first = gw.authorize_plan(_plan(decision_id="DEC-P7-DUP"))
    second = gw.authorize_plan(_plan(decision_id="DEC-P7-DUP"))
    assert first.approved is True
    assert second.approved is False
    assert "DUPLICATE_ORDER_INTENT_BLOCKED" in second.reason_codes
    assert "IDEMPOTENCY_KEY_ALREADY_USED" in second.reason_codes


def test_kill_switch_and_human_approval_block_before_adapter(tmp_path):
    gw = Phase7ExecutionGateway({"phase7.critical_journal_path": str(tmp_path / "journal.jsonl"), "phase7.kill_switch_active": True})
    result = gw.authorize_plan(_plan(decision_id="DEC-P7-KILL"))
    assert result.approved is False
    assert "KILL_SWITCH_ACTIVE" in result.reason_codes
    gw2 = Phase7ExecutionGateway({"phase7.critical_journal_path": str(tmp_path / "journal2.jsonl"), "phase7.human_approval_required": True, "phase7.human_approved": False})
    result2 = gw2.authorize_plan(_plan(decision_id="DEC-P7-HUMAN"))
    assert result2.approved is False
    assert "HUMAN_APPROVAL_REQUIRED" in result2.reason_codes


def test_critical_journal_failure_blocks_execution(tmp_path):
    journal = CriticalJournal(str(tmp_path / "journal.jsonl"), fail_writes=True)
    gw = Phase7ExecutionGateway({}, journal=journal)
    result = gw.authorize_plan(_plan(decision_id="DEC-P7-JOURNAL"))
    assert result.approved is False
    assert "CRITICAL_JOURNAL_WRITE_FAILED" in result.reason_codes
    assert "ORDER_INTENT_NOT_JOURNALED" in result.reason_codes


def test_lifecycle_rejects_invalid_jump():
    sm = OrderLifecycleManager(decision_id="D", runtime_mode="PAPER")
    with pytest.raises(Phase7OrderSafetyError):
        sm.transition(OrderLifecycleState.ORDER_SUBMITTED, "ILLEGAL")


def test_paper_live_parity_same_gate_until_adapter_boundary(tmp_path):
    paper = Phase7ExecutionGateway({"phase7.critical_journal_path": str(tmp_path / "paper.jsonl")})
    live = Phase7ExecutionGateway({"phase7.critical_journal_path": str(tmp_path / "live.jsonl"), "phase7.live_trading_enabled": True, "phase7.live_dry_run_only": False})
    live.broker_truth_store.publish(symbol="NIFTY", runtime_mode="LIVE", source="BROKER_REPAIR", writer_path="api_repair_scheduler_p0", reason_codes=("BROKER_TRUTH_READY",))
    pr = paper.authorize_plan(_plan(TradingMode.PAPER, decision_id="DEC-P7-PARITY"))
    lr = live.authorize_plan(_plan(TradingMode.LIVE, decision_id="DEC-P7-PARITY"))
    assert pr.paper_live_parity_status == "PAPER_LIVE_PARITY_OK"
    assert lr.paper_live_parity_status == "PAPER_LIVE_PARITY_OK"
    assert pr.lifecycle["state"] == lr.lifecycle["state"] == "ORDER_PREPARED"
    assert pr.risk_decision["approved"] == lr.risk_decision["approved"] is True


def test_live_dry_run_guard_prevents_real_order_call(tmp_path):
    broker = _Broker()
    router = ExecutionRouter(broker, {"phase7.enabled": True, "phase7.critical_journal_path": str(tmp_path / "journal.jsonl"), "phase7.live_trading_enabled": True, "phase7.live_dry_run_only": True})
    router.phase7_gateway.broker_truth_store.publish(symbol="NIFTY", runtime_mode="LIVE", source="BROKER_REPAIR", writer_path="api_repair_scheduler_p0", reason_codes=("BROKER_TRUTH_READY",))
    plan = _plan(TradingMode.LIVE, decision_id="DEC-P7-LIVE")
    plan.remarks = ["CONTROLLED_LIVE_APPROVED:DEC-P7-LIVE"]
    with pytest.raises(SmartExecutionSafetyError) as exc:
        router.execute(plan)
    assert "LIVE_ORDER_DRY_RUN_ONLY" in str(exc.value)
    assert broker.calls == []


def test_protection_missing_blocks_new_trade(tmp_path):
    gw = Phase7ExecutionGateway({"phase7.critical_journal_path": str(tmp_path / "journal.jsonl")})
    result = gw.authorize_plan(_plan(decision_id="DEC-P7-NOPROT", sl=None, target=None))
    assert result.approved is False
    assert "PROTECTION_PLAN_MISSING" in result.reason_codes
    assert "PROTECTION_MISSING_BLOCK_NEW_TRADE" in result.reason_codes


def test_snapshot_expired_blocks_order_intent(tmp_path):
    gw = Phase7ExecutionGateway({"phase7.critical_journal_path": str(tmp_path / "journal.jsonl")})
    result = gw.authorize_plan(_plan(decision_id="DEC-P7-EXPIRED"), snapshot_envelope={"snapshot_id": "SNAP-OLD", "valid_until_mono_ns": time.monotonic_ns() - 1})
    assert result.approved is False
    assert "DECISION_SNAPSHOT_EXPIRED" in result.reason_codes


def test_broker_truth_store_rejects_unapproved_writer():
    store = BrokerTruthStore()
    with pytest.raises(Phase7OrderSafetyError):
        store.publish(symbol="NIFTY", runtime_mode="PAPER", source="bad", writer_path="strategy_code")


def test_fill_verification_partial_fill_reports_exact_reasons(tmp_path):
    gw = Phase7ExecutionGateway({"phase7.critical_journal_path": str(tmp_path / "journal.jsonl")})
    report = gw.fill_reconciliation.verify(expected_qty=100, filled_qty=50)
    assert report[0] is False
    assert "PARTIAL_FILL_PENDING" in report[1]
    assert "FILL_QTY_MISMATCH" in report[1]


def test_legacy_order_lifecycle_module_contains_phase7_required_states():
    from optionedge_ai.execution.order_lifecycle_state_machine import OrderIntentLifecycleState
    required = {
        "INTENT_CREATED", "INTENT_JOURNALED", "RISK_APPROVED", "USER_APPROVED", "AUTO_APPROVED",
        "ORDER_PREPARED", "ORDER_SUBMITTED", "BROKER_ACCEPTED", "BROKER_REJECTED", "PARTIAL_FILL",
        "FILLED", "PROTECTION_PENDING", "PROTECTION_VERIFIED", "PROTECTION_MISSING", "EXIT_REQUESTED",
        "EXIT_SUBMITTED", "EXIT_FILLED", "CANCEL_REQUESTED", "CANCELLED", "RECONCILIATION_REQUIRED",
        "ORPHAN_ORDER_DETECTED", "ORPHAN_POSITION_DETECTED", "CLOSED", "FAILED_SAFE_BLOCKED",
    }
    actual = {state.value for state in OrderIntentLifecycleState}
    assert required.issubset(actual)


def test_dashboard_phase7_health_provider_is_read_only(tmp_path):
    from optionedge_ai.realtime_dashboard.phase7_order_authority_health import build_phase7_order_authority_health
    gw = Phase7ExecutionGateway({"phase7.critical_journal_path": str(tmp_path / "journal.jsonl")})
    gw.authorize_plan(_plan(decision_id="DEC-P7-DASH"))
    class Router:
        def phase7_system_health_snapshot(self):
            return gw.system_health_snapshot()
    health = build_phase7_order_authority_health(Router())
    assert health["schema_version"] == "phase7_order_authority_dashboard_health.v1"
    assert health["trade_hot_path"] is False
    assert health["current_decision_waits_for_dashboard"] is False
    assert health["lifecycle_state"] == "ORDER_PREPARED"


def test_reconciliation_repair_queues_through_phase6_scheduler_p0(tmp_path):
    from optionedge_ai.runtime.api_repair_scheduler import ApiRepairScheduler
    scheduler = ApiRepairScheduler()
    gw = Phase7ExecutionGateway({"phase7.critical_journal_path": str(tmp_path / "journal.jsonl")}, api_repair_scheduler=scheduler)
    report = gw.record_adapter_result(type("R", (), {"quantity": 50, "entry_price": 1.0, "trade_id": "PAPER-1"})(), expected_quantity=100)
    assert report["fill_verified"] is False
    assert report["repair_queued"] is True
    health = scheduler.health_snapshot()
    assert health["queue_depth_by_priority"].get("P0_BROKER_ORDER_TRUTH", 0) >= 1


def test_phase7_enabled_by_default_blocks_legacy_live_bypass():
    broker = _Broker()
    router = ExecutionRouter(broker, {"smart_execution.enabled": False})
    router.smart.prepare = lambda plan: (plan, router.smart.evaluate(plan))
    plan = _plan(TradingMode.LIVE, decision_id="DEC-P7-DEFAULT-LIVE")
    plan.remarks = ["CONTROLLED_LIVE_APPROVED:DEC-P7-DEFAULT-LIVE"]
    with pytest.raises(SmartExecutionSafetyError) as exc:
        router.execute(plan)
    assert "PHASE7_ORDER_AUTHORITY_BLOCKED" in str(exc.value)
    assert broker.calls == []


def test_margin_unknown_blocks_broker_truth_even_when_fresh(tmp_path):
    gw = Phase7ExecutionGateway({"phase7.critical_journal_path": str(tmp_path / "journal.jsonl")})
    gw.broker_truth_store.publish(symbol="NIFTY", runtime_mode="PAPER", source="paper", writer_path="paper_truth_source", margin_ready=None)
    result = gw.authorize_plan(_plan(decision_id="DEC-P7-MARGIN"))
    assert result.approved is False
    assert "BROKER_MARGIN_UNKNOWN" in result.reason_codes


def test_journal_failure_releases_idempotency_for_retry(tmp_path):
    idem = IdempotencyGuard()
    fail_journal = CriticalJournal(str(tmp_path / "journal.jsonl"), fail_writes=True)
    gw = Phase7ExecutionGateway({}, idempotency_guard=idem, journal=fail_journal)
    first = gw.authorize_plan(_plan(decision_id="DEC-P7-JOURNAL-RETRY"))
    assert first.approved is False
    assert "CRITICAL_JOURNAL_WRITE_FAILED" in first.reason_codes
    ok_journal = CriticalJournal(str(tmp_path / "journal2.jsonl"), fail_writes=False)
    gw2 = Phase7ExecutionGateway({}, idempotency_guard=idem, journal=ok_journal)
    second = gw2.authorize_plan(_plan(decision_id="DEC-P7-JOURNAL-RETRY"))
    assert "IDEMPOTENCY_KEY_ALREADY_USED" not in second.reason_codes


def test_adapter_result_advances_lifecycle_to_protection_verified(tmp_path):
    gw = Phase7ExecutionGateway({"phase7.critical_journal_path": str(tmp_path / "journal.jsonl")})
    auth = gw.authorize_plan(_plan(decision_id="DEC-P7-LIFECYCLE-FILL"))
    assert auth.lifecycle_state == "ORDER_PREPARED"
    submitted = gw.mark_adapter_submitted(auth)
    assert submitted.lifecycle_state == "ORDER_SUBMITTED"
    fill = gw.record_adapter_result(type("R", (), {"quantity": 100, "entry_price": 1.0, "trade_id": "PAPER-FILL"})(), expected_quantity=100, authority_result=submitted)
    assert fill["fill_verified"] is True
    assert fill["lifecycle_state"] == "PROTECTION_VERIFIED"


def test_journal_contains_required_phase7_fields(tmp_path):
    journal_path = tmp_path / "journal.jsonl"
    gw = Phase7ExecutionGateway({"phase7.critical_journal_path": str(journal_path)})
    result = gw.authorize_plan(_plan(decision_id="DEC-P7-JOURNAL-FIELDS"), snapshot_envelope={"snapshot_id": "SNAP-FIELDS", "state_versions": {"quote": "v1"}})
    assert result.approved is True
    import json
    row = json.loads(journal_path.read_text().splitlines()[0])
    for field in ["journal_id", "event_id", "timestamp", "runtime_mode", "decision_id", "snapshot_id", "symbol", "strategy", "state_vector_versions", "risk_policy_version", "broker_truth_version", "idempotency_key", "order_intent_fingerprint", "lifecycle_state", "previous_state", "next_state", "approval_status", "rejection_reason", "protection_plan_id"]:
        assert field in row
