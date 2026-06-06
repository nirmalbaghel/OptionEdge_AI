from datetime import date, datetime
from types import SimpleNamespace

from optionedge_ai.contracts.enums import MarketRegime, StrategyFamily
from optionedge_ai.contracts.models import StrategyProfile
from optionedge_ai.institutional_live_safety.order_lifecycle_state_machine import OrderLifecycleStateMachine
from optionedge_ai.intelligence.advanced_exit_intelligence_engine import AdvancedExitIntelligenceEngine
from optionedge_ai.intelligence.option_premium_risk_engine import OptionPremiumRiskEngine
from optionedge_ai.risk.capital.capital_config import CapitalConfig
from optionedge_ai.risk.capital.position_sizer import PositionSizer
from optionedge_ai.contracts.enums import OptionType, OrderType, TradingMode, TransactionType
from optionedge_ai.contracts.models import EntrySignal, ExecutionPlan, OptionLeg, RiskRewardResult


class Settings:
    def __init__(self, data=None):
        self.data = data or {}
    def get(self, key, default=None):
        return self.data.get(key, default)


def _profile():
    return StrategyProfile(
        name="bull_call_spread",
        family=StrategyFamily.DIRECTIONAL_SPREADS,
        best_regimes=[MarketRegime.TREND_UP],
        avoid_regimes=[],
        risk_type="DEFINED_RISK_DEBIT",
        description="test",
    )


def test_same_day_high_decay_bull_call_spread_is_hard_blocked():
    check = OptionPremiumRiskEngine(Settings()).evaluate(
        strategy_profile=_profile(),
        chain=SimpleNamespace(expiry=date.today().isoformat(), spread_score=75, liquidity_score=80, oi_score=70),
        volatility=SimpleNamespace(iv_rank=45, iv_percentile=50),
        prediction={"premium_decay_risk": "HIGH", "premium_momentum": "WEAK"},
        strike=SimpleNamespace(expiry=date.today().isoformat(), legs=[]),
    )
    assert check.approved is False
    assert check.severity == "BLOCK"
    assert check.action == "REJECT"
    assert check.metrics["same_day_expiry"] is True
    assert "Same-day expiry debit spread blocked" in check.reasons[0]


def test_debit_spread_collapse_forces_exit_not_hold():
    plan = AdvancedExitIntelligenceEngine(Settings({
        "exit_intelligence.spread_stop_loss_pct": 0.40,
        "exit_intelligence.spread_collapse_exit_pct": 0.80,
    })).evaluate_position(
        position={
            "strategy": "bull_call_spread",
            "entry_spread_value": 15.72,
            "current_spread_value": 0.05,
            "unrealized_pnl": -783.5,
            "qty": 50,
        },
        premium_context={"premium_decay_risk": "HIGH"},
    )
    assert plan.action == "EXIT_SPREAD_COLLAPSE"
    assert plan.exit_qty_pct == 100.0
    assert plan.urgency == "CRITICAL"
    assert "HOLD is not allowed" in " ".join(plan.notes)


def test_open_filled_position_without_protection_blocks_new_trade():
    out = OrderLifecycleStateMachine().evaluate(
        executions=[],
        orders=[],
        positions=[{
            "trade_id": "T1",
            "instrument": "NIFTY",
            "strategy": "bull_call_spread",
            "status": "PAPER_OPEN",
            "qty": 50,
            "remaining_qty": 50,
            "timestamp": datetime.now().isoformat(),
        }],
        symbol="NIFTY",
    )
    assert out["summary"]["status"] == "BLOCK"
    assert out["summary"]["new_trade_permission"] == "BLOCK_NEW_TRADE"
    row = out["orders"][0]
    assert row["fill_verified"] == "YES"
    assert row["protection_status"] == "MISSING"
    assert row["risk_status"] == "BLOCK"


def _leg(tx, strike, price, qty=50):
    return OptionLeg(
        instrument="NIFTY",
        expiry=date.today().isoformat(),
        strike=strike,
        option_type=OptionType.CE,
        transaction=tx,
        quantity=qty,
        price=price,
        tradingsymbol=f"NIFTY26MAY{int(strike)}CE",
        exchange="NFO",
        lot_size=50,
    )


def test_capital_sizer_uses_spread_quantity_not_sum_of_legs():
    legs = [_leg(TransactionType.BUY, 24100, 34.20), _leg(TransactionType.SELL, 24150, 18.48)]
    plan = ExecutionPlan(
        mode=TradingMode.PAPER,
        strategy_name="bull_call_spread",
        instrument="NIFTY",
        legs=legs,
        order_type=OrderType.MARKET,
        product="MIS",
        entry=EntrySignal(True, "MARKET", 0, 0, 0, None, "test"),
        risk_reward=RiskRewardResult(0, 0, 1.5, [], 0.5, 1.0, True, "test"),
    )
    estimate = PositionSizer(CapitalConfig()).estimate(plan, allowed_capital=10000)
    assert estimate.requested_quantity == 50
    assert estimate.leg_breakdown[-1]["spread_qty"] == 50
    assert estimate.leg_breakdown[-1]["leg_qty_total"] == 100
