from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import pytest

from optionedge_ai.contracts.enums import OptionType, OrderType, TradingMode, TransactionType
from optionedge_ai.contracts.models import EntrySignal, ExecutionPlan, ExitPlan, OptionLeg, RiskRewardResult, StrategyDecision, RegimeSnapshot
from optionedge_ai.contracts.enums import DecisionStatus, MarketRegime
from optionedge_ai.execution.controlled_live_enablement import ControlledLiveEnablementGate
from optionedge_ai.execution.execution_router import ExecutionRouter
from optionedge_ai.execution.restricted_live_dry_run import RestrictedLiveDryRunReadiness
from optionedge_ai.execution_intelligence.smart_execution_router import SmartExecutionSafetyError
from optionedge_ai.orchestration.app_orchestrator import AppOrchestrator


class Settings(dict):
    def get(self, path, default=None):
        cur = self
        for part in str(path).split('.'):
            if not isinstance(cur, dict) or part not in cur:
                return default
            cur = cur[part]
        return cur


class LogCapture:
    def __init__(self):
        self.rows = []
    def log(self, category, row):
        self.rows.append((category, row))


class FakeBroker:
    def __init__(self):
        self.place_order_plan_calls = 0
    def place_order_plan(self, plan):
        self.place_order_plan_calls += 1
        return {"status": "PLACED", "decision_id": plan.decision_id}
    def positions(self):
        return []
    def orders(self):
        return []
    def trades(self):
        return []


class FakePositionTracker:
    def __init__(self, rows=None):
        self.rows = list(rows or [])
    def load_open_positions(self):
        return list(self.rows)


class FakeKillSwitch:
    def __init__(self, approved=True, kill_active=False):
        self.approved = approved
        self.kill_active = kill_active
    def assert_trading_allowed(self):
        return type("KillDecision", (), {"approved": self.approved, "kill_active": self.kill_active, "reason": "ok", "action": "ALLOW"})()


class DataTruth:
    approved = True


class CapitalDecision:
    approved = True
    required_capital = 1750.0
    status = "APPROVED"


@dataclass
class Confirmation:
    approved: bool = True
    status: str = "APPROVED"
    reason: str = "Approved"
    decision_id: str = "D106"
    instrument: str = "NIFTY"
    strategy: str = "bear_put_spread"
    mode: str = "LIVE"
    requested_at: str = datetime.now().isoformat(timespec="seconds")
    responded_at: str = datetime.now().isoformat(timespec="seconds")
    response_text: str = "YES D106"
    responder: str = "UNIT_TEST"
    timeout_seconds: float = 90.0
    config_enabled: bool = True
    telegram_attempted: bool = True
    telegram_success: bool = True
    def to_dict(self):
        return dict(self.__dict__)


def sample_plan(mode=TradingMode.LIVE, remarks=None):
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
        decision_id="D106",
        remarks=list(remarks or []),
    )


def sample_decision():
    return StrategyDecision(
        timestamp=datetime.now(),
        status=DecisionStatus.APPROVED,
        instrument="NIFTY",
        selected_strategy="bear_put_spread",
        final_score=88.0,
        regime=RegimeSnapshot(datetime.now(), MarketRegime.TREND_DOWN, 80, 80, 20, 70, 20),
        candidates=[],
        strike_selection=None,
        risk_reward=None,
        execution_plan=sample_plan(),
        reasons=[],
        decision_id="D106",
        market_snapshot_id="S106",
    )


def build_app(settings=None):
    app = AppOrchestrator.__new__(AppOrchestrator)
    app.settings = settings or Settings({"controlled_live": {"enabled": True, "max_open_live_trades": 1, "max_daily_loss": 5000, "max_per_trade_risk": 4000}, "smart_execution": {"enabled": False}})
    app.logs = LogCapture()
    app.broker = FakeBroker()
    app.position_tracker = FakePositionTracker()
    app.kill_switch = FakeKillSwitch()
    app.restricted_live_dry_run = RestrictedLiveDryRunReadiness(app.settings)
    app.controlled_live_gate = ControlledLiveEnablementGate(app.settings)
    return app


def test_runtime_restricted_dry_run_logs_truth_without_real_order():
    app = build_app()
    report = app._evaluate_runtime_restricted_live_dry_run(
        decision=sample_decision(), plan=sample_plan(), ids={"decision_id": "D106", "trade_id": "T106", "snapshot_id": "S106"}, data_truth_safe=True, capital_truth_safe=True
    )
    assert report.approved is True
    assert report.order_count == 2
    assert app.broker.place_order_plan_calls == 0
    categories = [c for c, _ in app.logs.rows]
    assert "restricted_live_dry_run" in categories
    assert "controlled_live_order_preview" in categories


def test_runtime_controlled_live_blocks_when_config_disabled():
    app = build_app(Settings({"controlled_live": {"enabled": False}, "smart_execution": {"enabled": False}}))
    dry = app._evaluate_runtime_restricted_live_dry_run(decision=sample_decision(), plan=sample_plan(), ids={"decision_id":"D106"}, data_truth_safe=True, capital_truth_safe=True)
    report = app._evaluate_runtime_controlled_live_gate(
        decision=sample_decision(), plan=sample_plan(), ids={"decision_id":"D106"}, restricted_live_report=dry, confirmation=Confirmation(), capital_decision=CapitalDecision(), post_confirmation_data_truth=DataTruth()
    )
    assert report.approved is False
    assert "CONTROLLED_LIVE_NOT_ENABLED" in report.block_codes
    assert app.broker.place_order_plan_calls == 0


def test_runtime_controlled_live_blocks_bypassed_telegram_as_missing_manual_approval():
    app = build_app()
    dry = app._evaluate_runtime_restricted_live_dry_run(decision=sample_decision(), plan=sample_plan(), ids={"decision_id":"D106"}, data_truth_safe=True, capital_truth_safe=True)
    bypassed = Confirmation(approved=True, status="BYPASSED_DISABLED_OR_MODE_NOT_APPLICABLE", config_enabled=False, telegram_attempted=False)
    report = app._evaluate_runtime_controlled_live_gate(
        decision=sample_decision(), plan=sample_plan(), ids={"decision_id":"D106"}, restricted_live_report=dry, confirmation=bypassed, capital_decision=CapitalDecision(), post_confirmation_data_truth=DataTruth()
    )
    assert report.approved is False
    assert "MANUAL_APPROVAL_MISSING" in report.block_codes


def test_runtime_controlled_live_approves_only_with_all_gates_and_router_marker_required():
    app = build_app()
    plan = sample_plan()
    dry = app._evaluate_runtime_restricted_live_dry_run(decision=sample_decision(), plan=plan, ids={"decision_id":"D106"}, data_truth_safe=True, capital_truth_safe=True)
    report = app._evaluate_runtime_controlled_live_gate(
        decision=sample_decision(), plan=plan, ids={"decision_id":"D106"}, restricted_live_report=dry, confirmation=Confirmation(), capital_decision=CapitalDecision(), post_confirmation_data_truth=DataTruth()
    )
    assert report.approved is True
    marker = report.approval_remark()
    assert marker == "CONTROLLED_LIVE_APPROVED:D106"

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
    router.smart.prepare = lambda p: (p, router.smart.evaluate(p))
    with pytest.raises(SmartExecutionSafetyError):
        router.execute(sample_plan())
    assert broker.place_order_plan_calls == 0
    allowed = sample_plan(remarks=[marker])
    router.execute(allowed)
    assert broker.place_order_plan_calls == 1


def test_runtime_controlled_live_blocks_post_approval_data_truth_failure():
    app = build_app()
    dry = app._evaluate_runtime_restricted_live_dry_run(decision=sample_decision(), plan=sample_plan(), ids={"decision_id":"D106"}, data_truth_safe=True, capital_truth_safe=True)
    unsafe = type("UnsafeTruth", (), {"approved": False})()
    report = app._evaluate_runtime_controlled_live_gate(
        decision=sample_decision(), plan=sample_plan(), ids={"decision_id":"D106"}, restricted_live_report=dry, confirmation=Confirmation(), capital_decision=CapitalDecision(), post_confirmation_data_truth=unsafe
    )
    assert report.approved is False
    assert "DATA_TRUTH_UNSAFE" in report.block_codes
