from __future__ import annotations

import pytest

from optionedge_ai.contracts.enums import OptionType, OrderType, TradingMode, TransactionType
from optionedge_ai.contracts.models import EntrySignal, ExecutionPlan, ExitPlan, OptionLeg, RiskRewardResult
from optionedge_ai.execution.restricted_live_dry_run import (
    BROKER_ORDERS_UNAVAILABLE,
    BROKER_POSITIONS_UNAVAILABLE,
    BROKER_QTY_MISMATCH,
    BROKER_TRADES_UNAVAILABLE,
    KILL_SWITCH_ACTIVE,
    LIVE_DRY_RUN_PROTECTION_PLAN_MISSING,
    ORPHAN_BROKER_POSITION,
    RestrictedLiveDryRunReadiness,
    RestrictedLiveOrderPreviewStateMachine,
)


class FakeBroker:
    def __init__(self, positions=None, orders=None, trades=None, fail=None):
        self._positions = positions if positions is not None else []
        self._orders = orders if orders is not None else []
        self._trades = trades if trades is not None else []
        self.fail = set(fail or [])
        self.place_order_calls = 0

    def positions(self):
        if "positions" in self.fail:
            raise RuntimeError("positions unavailable")
        return {"net": list(self._positions), "day": []}

    def orders(self):
        if "orders" in self.fail:
            raise RuntimeError("orders unavailable")
        return list(self._orders)

    def trades(self):
        if "trades" in self.fail:
            raise RuntimeError("trades unavailable")
        return list(self._trades)

    def place_order(self, *args, **kwargs):  # must never be called by restricted dry-run
        self.place_order_calls += 1
        raise AssertionError("restricted live dry-run must not call place_order")


def sample_plan(with_protection=True):
    legs = [
        OptionLeg("NIFTY", "2026-06-04", 25000, OptionType.PE, TransactionType.BUY, 50, price=80.0, tradingsymbol="NIFTY26JUN25000PE", instrument_token=111, lot_size=50),
        OptionLeg("NIFTY", "2026-06-04", 24900, OptionType.PE, TransactionType.SELL, 50, price=45.0, tradingsymbol="NIFTY26JUN24900PE", instrument_token=112, lot_size=50),
    ]
    exit_plan = ExitPlan(stop_rules=[{"spread_value": 20.0}], target_rules=[{"spread_value": 70.0}]) if with_protection else ExitPlan()
    return ExecutionPlan(
        mode=TradingMode.RESTRICTED,
        strategy_name="bear_put_spread",
        instrument="NIFTY",
        legs=legs,
        order_type=OrderType.LIMIT,
        product="MIS",
        entry=EntrySignal(True, "LIMIT", 35.0, 20.0 if with_protection else None, 70.0 if with_protection else None, None, "approved"),
        risk_reward=RiskRewardResult(3000, 1750, 1.7, [], 0.55, 250, True, "ok"),
        exit_plan=exit_plan,
        decision_id="D104",
    )


def test_valid_restricted_live_dry_run_builds_order_preview_and_never_places_order():
    broker = FakeBroker()
    report = RestrictedLiveDryRunReadiness().evaluate(plan=sample_plan(), broker=broker)
    assert report.approved is True
    assert report.status == "APPROVED"
    assert report.order_count == 2
    assert report.protection_plan_status == "READY"
    assert broker.place_order_calls == 0
    assert all(row["real_order_placement"] == "NOT_CALLED_RESTRICTED_DRY_RUN" for row in report.order_preview)
    assert [e.state for e in report.state_events][-1] == "LIVE_DRY_RUN_APPROVED"


def test_broker_truth_unavailable_blocks_fail_closed():
    broker = FakeBroker(fail={"positions", "orders", "trades"})
    report = RestrictedLiveDryRunReadiness().evaluate(plan=sample_plan(), broker=broker)
    assert report.approved is False
    assert BROKER_POSITIONS_UNAVAILABLE in report.block_codes
    assert BROKER_ORDERS_UNAVAILABLE in report.block_codes
    assert BROKER_TRADES_UNAVAILABLE in report.block_codes
    assert broker.place_order_calls == 0


def test_orphan_broker_position_blocks_live_dry_run():
    broker = FakeBroker(positions=[{"exchange": "NFO", "product": "MIS", "tradingsymbol": "NIFTY26JUN25100PE", "quantity": 50}])
    report = RestrictedLiveDryRunReadiness().evaluate(plan=sample_plan(), broker=broker, internal_positions=[])
    assert report.approved is False
    assert ORPHAN_BROKER_POSITION in report.block_codes
    assert report.broker_internal_diffs[0].status == "BROKER_ONLY"


def test_internal_broker_quantity_mismatch_blocks_live_dry_run():
    internal = [{"exchange": "NFO", "product": "MIS", "tradingsymbol": "NIFTY26JUN25000PE", "quantity": 50}]
    broker_rows = [{"exchange": "NFO", "product": "MIS", "tradingsymbol": "NIFTY26JUN25000PE", "quantity": 25}]
    report = RestrictedLiveDryRunReadiness().evaluate(plan=sample_plan(), broker=FakeBroker(positions=broker_rows), internal_positions=internal)
    assert report.approved is False
    assert BROKER_QTY_MISMATCH in report.block_codes
    assert report.broker_internal_diffs[0].status == "QUANTITY_MISMATCH"


def test_kill_switch_blocks_live_dry_run():
    report = RestrictedLiveDryRunReadiness().evaluate(plan=sample_plan(), broker=FakeBroker(), kill_switch_decision={"approved": False, "kill_active": True})
    assert report.approved is False
    assert KILL_SWITCH_ACTIVE in report.block_codes


def test_protection_preview_missing_blocks_live_dry_run():
    report = RestrictedLiveDryRunReadiness().evaluate(plan=sample_plan(with_protection=False), broker=FakeBroker())
    assert report.approved is False
    assert LIVE_DRY_RUN_PROTECTION_PLAN_MISSING in report.block_codes
    assert report.protection_plan_status == "MISSING"


def test_invalid_order_state_transition_rejected_and_logged():
    sm = RestrictedLiveOrderPreviewStateMachine("D104", "bear_put_spread", "NIFTY")
    with pytest.raises(ValueError):
        sm.transition("LIVE_DRY_RUN_APPROVED", "cannot skip broker truth")
    assert sm.events[-1].state == "LIVE_DRY_RUN_ERROR"
    assert "INVALID_TRANSITION" in sm.events[-1].reason
