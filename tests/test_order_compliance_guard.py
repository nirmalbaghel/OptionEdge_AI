import pytest

from optionedge_ai.contracts.enums import OptionType, OrderType, TradingMode, TransactionType
from optionedge_ai.contracts.models import EntrySignal, ExecutionPlan, OptionLeg, RiskRewardResult
from optionedge_ai.execution.order_compliance_guard import LiveOrderComplianceGuard, OrderComplianceError
from optionedge_ai.execution.order_plan_builder import OrderPlanBuilder


class _Settings:
    def __init__(self, data=None):
        self.data = data or {}

    def get(self, dotted, default=None):
        cur = self.data
        for part in dotted.split("."):
            if not isinstance(cur, dict) or part not in cur:
                return default
            cur = cur[part]
        return cur


def _plan(order_type=OrderType.LIMIT):
    leg = OptionLeg(
        "NIFTY",
        "2026-06-25",
        23500,
        OptionType.CE,
        TransactionType.BUY,
        75,
        100.0,
        tradingsymbol="NIFTY26JUN23500CE",
        instrument_token=12345,
        lot_size=75,
    )
    return ExecutionPlan(
        TradingMode.LIVE,
        "bull_call_spread",
        "NIFTY",
        [leg],
        order_type,
        "MIS",
        EntrySignal(True, "LIMIT", 100.0, 80.0, 140.0, None, "ok"),
        RiskRewardResult(1000, 500, 2.0, [23600], 0.55, 100, True, "ok"),
        decision_id="DEC-UNIT-1",
    )


def _guard(settings=None):
    return LiveOrderComplianceGuard(
        _Settings(
            settings
            or {
                "execution": {
                    "allowed_algo_order_types": ["LIMIT"],
                    "allow_market_algo_orders": False,
                    "allow_ioc_algo_orders": False,
                    "require_algo_order_tag": True,
                    "algo_order_rate_guard_enabled": True,
                    "max_algo_orders_per_second": 1,
                }
            }
        )
    )


def test_limit_order_with_oeai_tag_is_compliance_approved():
    plan = _plan(OrderType.LIMIT)
    orders = OrderPlanBuilder().build(plan)

    decision = _guard().assert_plan_allowed(plan, orders)

    assert decision.approved is True
    assert decision.status == "APPROVED"


def test_market_order_is_blocked_for_algo_execution():
    plan = _plan(OrderType.MARKET)
    orders = OrderPlanBuilder().build(plan)

    decision = _guard().evaluate_plan(plan, orders)

    assert decision.approved is False
    assert any("MARKET_ORDER_BLOCKED_FOR_ALGO" in reason for reason in decision.reasons)


def test_missing_audit_tag_is_blocked():
    plan = _plan(OrderType.LIMIT)
    order = OrderPlanBuilder().build(plan)[0]
    order = type(order)(**{**order.__dict__, "tag": "BADTAG"})

    decision = _guard().evaluate_plan(plan, [order])

    assert decision.approved is False
    assert any("ALGO_AUDIT_TAG_MISSING" in reason for reason in decision.reasons)


def test_rate_guard_blocks_more_than_configured_ops():
    plan = _plan(OrderType.LIMIT)
    order = OrderPlanBuilder().build(plan)[0]
    guard = _guard()

    guard.reserve_order(plan, order)
    with pytest.raises(OrderComplianceError, match="ALGO_ORDER_RATE_LIMIT_EXCEEDED"):
        guard.reserve_order(plan, order)
