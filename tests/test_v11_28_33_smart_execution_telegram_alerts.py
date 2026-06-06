from __future__ import annotations

from datetime import datetime

from optionedge_ai.config.settings import Settings
from optionedge_ai.contracts.enums import OptionType, OrderType, TradingMode, TransactionType
from optionedge_ai.contracts.models import EntrySignal, ExecutionPlan, OptionLeg, RiskRewardResult
from optionedge_ai.execution_intelligence.smart_execution_router import SmartExecutionRouter, SmartExecutionSafetyError
from optionedge_ai.notifications.notification_models import NotificationEnvelope
from optionedge_ai.notifications.telegram_alert_intelligence import TelegramAlertIntelligence


def _plan(with_quotes=True):
    leg1 = OptionLeg("BANKNIFTY", "2026-05-26", 54000, OptionType.CE, TransactionType.BUY, 30, price=120.0, tradingsymbol="BANKNIFTY26MAY54000CE", lot_size=30)
    leg2 = OptionLeg("BANKNIFTY", "2026-05-26", 54100, OptionType.CE, TransactionType.SELL, 30, price=85.0, tradingsymbol="BANKNIFTY26MAY54100CE", lot_size=30)
    plan = ExecutionPlan(
        mode=TradingMode.PAPER,
        strategy_name="bull_call_spread",
        instrument="BANKNIFTY",
        legs=[leg1, leg2],
        order_type=OrderType.LIMIT,
        product="MIS",
        entry=EntrySignal(True, "ENTRY", 0, 0, 0, None, "test"),
        risk_reward=RiskRewardResult(None, None, 1.5, [], 0.55, 10, True, "ok"),
        decision_id="D1",
    )
    if with_quotes:
        plan.metadata = {
            "leg_quotes": {
                "BANKNIFTY26MAY54000CE": {"bid": 119.5, "ask": 120.5, "bid_qty": 120, "ask_qty": 120, "quote_age_seconds": 2},
                "BANKNIFTY26MAY54100CE": {"bid": 84.5, "ask": 85.5, "bid_qty": 120, "ask_qty": 120, "quote_age_seconds": 2},
            }
        }
    return plan


def _settings():
    return Settings({
        "smart_execution": {
            "enabled": True,
            "fail_closed": True,
            "require_depth": True,
            "max_bid_ask_spread_pct": 4.0,
            "max_impact_cost_pct": 1.25,
            "max_expected_slippage_pct": 1.5,
            "min_fill_probability": 62,
            "min_execution_quality_score": 70,
        }
    })


def test_smart_execution_approves_tight_deep_spread():
    router = SmartExecutionRouter(_settings())
    d = router.evaluate(_plan(True))
    assert d.approved
    assert d.execution_style in {"PASSIVE_LIMIT", "MID_LIMIT", "AGGRESSIVE_LIMIT"}
    assert d.fill_probability >= 62
    assert d.quality_score >= 70


def test_smart_execution_blocks_missing_bid_ask_depth():
    router = SmartExecutionRouter(_settings())
    d = router.evaluate(_plan(False))
    assert not d.approved
    assert "MISSING_BID_ASK" in str(d.reasons)
    try:
        router.prepare(_plan(False))
    except SmartExecutionSafetyError:
        pass
    else:
        raise AssertionError("missing bid/ask must fail closed")


def test_telegram_alert_intelligence_suppresses_startup_and_allows_trade_alert():
    ai = TelegramAlertIntelligence({"market_hours_only": False})
    startup = NotificationEnvelope("1", datetime.now().isoformat(), "WARNING", "SYSTEM_STARTUP", "startup", metadata={"purpose": "startup_route_verification"})
    assert not ai.evaluate(startup).approved
    trade = NotificationEnvelope("2", datetime.now().isoformat(), "WARNING", "TRADE_EXECUTED", "executed", metadata={"instrument": "NIFTY"})
    assert ai.evaluate(trade).approved
