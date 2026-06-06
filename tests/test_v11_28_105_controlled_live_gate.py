from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from optionedge_ai.contracts.enums import OptionType, OrderType, TradingMode, TransactionType
from optionedge_ai.contracts.models import EntrySignal, ExecutionPlan, ExitPlan, OptionLeg, RiskRewardResult
from optionedge_ai.execution.controlled_live_enablement import (
    BROKER_TRUTH_NOT_APPROVED,
    CONTROLLED_LIVE_NOT_ENABLED,
    ControlledLiveEnablementGate,
    ControlledLiveStateMachine,
    MANUAL_APPROVAL_EXPIRED,
    MANUAL_APPROVAL_MISSING,
    MULTIPLE_LIVE_TRADES_BLOCKED,
    ORDER_PREVIEW_NOT_READY,
    PROTECTION_PREVIEW_NOT_READY,
    RESTRICTED_DRY_RUN_NOT_APPROVED,
    UNDEFINED_RISK_STRATEGY_BLOCKED,
)
from optionedge_ai.execution.execution_router import ExecutionRouter
from optionedge_ai.execution_intelligence.smart_execution_router import SmartExecutionSafetyError


class Settings(dict):
    def get(self, path, default=None):
        cur = self
        for part in str(path).split('.'):
            if not isinstance(cur, dict) or part not in cur:
                return default
            cur = cur[part]
        return cur


class FakeBroker:
    def __init__(self):
        self.place_order_plan_calls = 0
    def place_order_plan(self, plan):
        self.place_order_plan_calls += 1
        return {"status": "PLACED", "decision_id": plan.decision_id}


def sample_plan(mode=TradingMode.LIVE, remarks=None, naked=False):
    if naked:
        legs = [OptionLeg("NIFTY", "2026-06-04", 25000, OptionType.CE, TransactionType.SELL, 50, price=80.0, tradingsymbol="NIFTY26JUN25000CE", instrument_token=111, lot_size=50)]
    else:
        legs = [
            OptionLeg("NIFTY", "2026-06-04", 25000, OptionType.PE, TransactionType.BUY, 50, price=80.0, tradingsymbol="NIFTY26JUN25000PE", instrument_token=111, lot_size=50),
            OptionLeg("NIFTY", "2026-06-04", 24900, OptionType.PE, TransactionType.SELL, 50, price=45.0, tradingsymbol="NIFTY26JUN24900PE", instrument_token=112, lot_size=50),
        ]
    return ExecutionPlan(
        mode=mode,
        strategy_name="bear_put_spread",
        instrument="NIFTY",
        legs=legs,
        order_type=OrderType.LIMIT,
        product="MIS",
        entry=EntrySignal(True, "LIMIT", 35.0, 20.0, 70.0, None, "approved"),
        risk_reward=RiskRewardResult(3000, 1750, 1.7, [], 0.55, 250, True, "ok"),
        exit_plan=ExitPlan(stop_rules=[{"spread_value": 20.0}], target_rules=[{"spread_value": 70.0}]),
        decision_id="D105",
        remarks=list(remarks or []),
    )


def approved_dry_run(order_preview=True, protection=True, broker_safe=True):
    return {
        "approved": bool(order_preview and protection and broker_safe),
        "status": "APPROVED" if order_preview and protection and broker_safe else "BLOCKED",
        "broker_truth_status": "SAFE" if broker_safe else "UNAVAILABLE",
        "protection_plan_status": "READY" if protection else "MISSING",
        "order_count": 2 if order_preview else 0,
        "order_preview": [
            {"exchange":"NFO","tradingsymbol":"NIFTY26JUN25000PE","transaction_type":"BUY","quantity":50,"product":"MIS","order_type":"LIMIT","price":80.0,"tag":"OEAI-D105-1"},
            {"exchange":"NFO","tradingsymbol":"NIFTY26JUN24900PE","transaction_type":"SELL","quantity":50,"product":"MIS","order_type":"LIMIT","price":45.0,"tag":"OEAI-D105-2"},
        ] if order_preview else [],
        "block_codes": [] if order_preview and protection and broker_safe else ["TEST_BLOCK"],
    }


def approval(plan=None, expires_delta_minutes=5, **extra):
    plan = plan or sample_plan()
    d = {
        "decision_id": plan.decision_id,
        "strategy": plan.strategy_name,
        "symbol": plan.instrument,
        "expiry": plan.legs[0].expiry,
        "legs": [{"tradingsymbol": l.tradingsymbol, "quantity": l.quantity} for l in plan.legs],
        "max_loss": plan.risk_reward.max_loss,
        "capital_required": plan.risk_reward.max_loss,
        "approved": True,
        "approval_timestamp": datetime.now().isoformat(timespec="seconds"),
        "expiry_timestamp": (datetime.now() + timedelta(minutes=expires_delta_minutes)).isoformat(timespec="seconds"),
        "approver": "TEST",
        "source": "UNIT_TEST",
    }
    d.update(extra)
    return d


def enabled_settings(**extra):
    base = {"controlled_live": {"enabled": True, "max_open_live_trades": 1, "max_daily_loss": 5000, "max_per_trade_risk": 4000}}
    base["controlled_live"].update(extra)
    return Settings(base)


def test_controlled_live_blocked_by_default():
    report = ControlledLiveEnablementGate().evaluate(plan=sample_plan(), dry_run_report=approved_dry_run(), manual_approval=approval())
    assert report.approved is False
    assert CONTROLLED_LIVE_NOT_ENABLED in report.block_codes
    assert report.real_order_placement == "NOT_CALLED_CONTROLLED_LIVE_GATE"


def test_manual_approval_missing_block():
    report = ControlledLiveEnablementGate(enabled_settings()).evaluate(plan=sample_plan(), dry_run_report=approved_dry_run(), manual_approval=None)
    assert report.approved is False
    assert MANUAL_APPROVAL_MISSING in report.block_codes
    assert report.manual_approval_status == "MISSING"


def test_manual_approval_expired_block():
    report = ControlledLiveEnablementGate(enabled_settings()).evaluate(plan=sample_plan(), dry_run_report=approved_dry_run(), manual_approval=approval(expires_delta_minutes=-1))
    assert report.approved is False
    assert MANUAL_APPROVAL_EXPIRED in report.block_codes
    assert report.manual_approval_status == "EXPIRED"


def test_restricted_dry_run_not_approved_block():
    report = ControlledLiveEnablementGate(enabled_settings()).evaluate(plan=sample_plan(), dry_run_report=approved_dry_run(order_preview=False), manual_approval=approval())
    assert report.approved is False
    assert RESTRICTED_DRY_RUN_NOT_APPROVED in report.block_codes


def test_broker_truth_not_approved_block():
    report = ControlledLiveEnablementGate(enabled_settings()).evaluate(plan=sample_plan(), dry_run_report=approved_dry_run(broker_safe=False), manual_approval=approval())
    assert report.approved is False
    assert BROKER_TRUTH_NOT_APPROVED in report.block_codes


def test_protection_preview_not_ready_block():
    report = ControlledLiveEnablementGate(enabled_settings()).evaluate(plan=sample_plan(), dry_run_report=approved_dry_run(protection=False), manual_approval=approval())
    assert report.approved is False
    assert PROTECTION_PREVIEW_NOT_READY in report.block_codes


def test_order_preview_not_ready_block():
    report = ControlledLiveEnablementGate(enabled_settings()).evaluate(plan=sample_plan(), dry_run_report=approved_dry_run(order_preview=False), manual_approval=approval())
    assert report.approved is False
    assert ORDER_PREVIEW_NOT_READY in report.block_codes


def test_one_live_trade_limit_block():
    report = ControlledLiveEnablementGate(enabled_settings()).evaluate(plan=sample_plan(), dry_run_report=approved_dry_run(), manual_approval=approval(), open_live_trades=1)
    assert report.approved is False
    assert MULTIPLE_LIVE_TRADES_BLOCKED in report.block_codes


def test_undefined_risk_strategy_block():
    p = sample_plan(naked=True)
    report = ControlledLiveEnablementGate(enabled_settings()).evaluate(plan=p, dry_run_report=approved_dry_run(), manual_approval=approval(p))
    assert report.approved is False
    assert UNDEFINED_RISK_STRATEGY_BLOCKED in report.block_codes


def test_valid_controlled_live_approval():
    p = sample_plan()
    report = ControlledLiveEnablementGate(enabled_settings()).evaluate(plan=p, dry_run_report=approved_dry_run(), manual_approval=approval(p))
    assert report.approved is True
    assert report.status == "CONTROLLED_LIVE_APPROVED"
    assert report.block_codes == []
    assert report.approval_remark() == "CONTROLLED_LIVE_APPROVED:D105"


def test_execution_router_cannot_bypass_controlled_live_gate():
    broker = FakeBroker()
    router = ExecutionRouter(broker, settings=Settings({"smart_execution": {"enabled": False}}))
    p = sample_plan()
    router.smart.prepare = lambda plan: (plan, router.smart.evaluate(plan))
    with pytest.raises(SmartExecutionSafetyError):
        router.execute(p)
    assert broker.place_order_plan_calls == 0


def test_execution_router_allows_live_only_with_gate_remark():
    broker = FakeBroker()
    router = ExecutionRouter(
        broker,
        settings=Settings({
            "smart_execution": {"enabled": False},
            "phase7": {"enabled": True, "live_trading_enabled": True, "live_dry_run_only": False},
        }),
    )
    router.phase7_gateway.broker_truth_store.publish(
        symbol="NIFTY",
        runtime_mode="LIVE",
        source="BROKER_REPAIR",
        writer_path="api_repair_scheduler_p0",
        reason_codes=("BROKER_TRUTH_READY",),
    )
    p = sample_plan(remarks=["CONTROLLED_LIVE_APPROVED:D105"])
    router.smart.prepare = lambda plan: (plan, router.smart.evaluate(plan))
    result = router.execute(p)
    assert result["status"] == "PLACED"
    assert broker.place_order_plan_calls == 1


def test_invalid_controlled_live_state_transition_rejected():
    sm = ControlledLiveStateMachine("D105", "bear_put_spread", "NIFTY")
    with pytest.raises(ValueError):
        sm.transition("CONTROLLED_LIVE_APPROVED", "cannot skip request")
    assert sm.events[-1].state == "CONTROLLED_LIVE_ERROR"
    assert "INVALID_TRANSITION" in sm.events[-1].reason
