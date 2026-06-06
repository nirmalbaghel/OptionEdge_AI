from optionedge_ai.pricing.position_price_utils import (
    build_position_price_snapshot,
    managed_position_trade_entry,
)
from optionedge_ai.contracts.models import OptionLeg, ExecutionPlan, EntrySignal, RiskRewardResult
from optionedge_ai.contracts.enums import TradingMode, TransactionType, OptionType, OrderType
from optionedge_ai.execution.paper_executor import PaperExecutor
from optionedge_ai.position_management.models import PositionLegState, ManagedPosition
from optionedge_ai.contracts.models import SCHEMA_VERSION


def _leg(tx, strike, price, qty=50, sym=None):
    return OptionLeg(
        instrument="NIFTY",
        expiry="2026-05-26",
        strike=strike,
        option_type=OptionType.CE,
        transaction=tx,
        quantity=qty,
        price=price,
        tradingsymbol=sym or f"NIFTY26MAY{int(strike)}CE",
        exchange="NFO",
        lot_size=50,
    )


def test_bull_call_spread_entry_uses_net_debit_not_avg_leg_price():
    legs = [_leg(TransactionType.BUY, 24100, 34.20), _leg(TransactionType.SELL, 24150, 18.48)]
    pricing = managed_position_trade_entry(legs)
    assert pricing["entry_spread_value"] == 15.72
    assert pricing["spread_qty"] == 50
    assert pricing["leg_qty_total"] == 100


def test_paper_executor_stores_spread_qty_and_entry_value():
    legs = [_leg(TransactionType.BUY, 24100, 34.20), _leg(TransactionType.SELL, 24150, 18.48)]
    plan = ExecutionPlan(
        mode=TradingMode.PAPER,
        strategy_name="bull_call_spread",
        instrument="NIFTY",
        legs=legs,
        order_type=OrderType.MARKET,
        product="MIS",
        entry=EntrySignal(approved=True, entry_type="MARKET", trigger_price=0, stop_loss=0, target=0, trailing=None, reason="test"),
        risk_reward=RiskRewardResult(max_profit=1714, max_loss=786, rr_ratio=1.5, breakevens=[], probability_of_profit=0.5, expected_value=1.0, approved=True, reason="test"),
    )
    trade = PaperExecutor().execute(plan)
    assert trade.entry_price == 15.72
    assert trade.quantity == 50


def test_missing_zero_ltp_does_not_become_false_full_loss():
    legs = [
        PositionLegState("L1", "NIFTY", "2026-05-26", 24100, "CE", "BUY", 50, 50, 34.20, 34.20, tradingsymbol="B"),
        PositionLegState("L2", "NIFTY", "2026-05-26", 24150, "CE", "SELL", 50, 50, 18.48, 18.48, tradingsymbol="S"),
    ]
    snap = build_position_price_snapshot(legs, strategy="bull_call_spread", broker_prices={"B": 0.0, "S": 0.0})
    assert snap.price_status in {"ZERO_LTP_IGNORED", "STALE_LAST_KNOWN"}
    assert snap.entry_spread_value == 15.72
    assert snap.spread_qty == 50
    # Uses last-known entry prices, not a fake zero-current full loss.
    assert snap.unrealized_pnl == 0.0


def test_negative_debit_spread_marked_invalid():
    legs = [
        PositionLegState("L1", "BANKNIFTY", "2026-05-26", 55500, "CE", "BUY", 15, 15, 103.5, 0.45, tradingsymbol="B"),
        PositionLegState("L2", "BANKNIFTY", "2026-05-26", 56000, "CE", "SELL", 15, 15, 0.0, 0.50, tradingsymbol="S"),
    ]
    snap = build_position_price_snapshot(legs, strategy="bull_call_spread")
    assert snap.current_spread_value < 0
    assert snap.price_status == "CROSSED_OR_STALE_LTP"
    assert snap.pnl_reliability == "INVALID"


def test_managed_position_update_pnl_persists_price_status():
    legs = [
        PositionLegState("L1", "NIFTY", "2026-05-26", 24100, "CE", "BUY", 50, 50, 34.20, 40.0, tradingsymbol="B"),
        PositionLegState("L2", "NIFTY", "2026-05-26", 24150, "CE", "SELL", 50, 50, 18.48, 20.0, tradingsymbol="S"),
    ]
    p = ManagedPosition(SCHEMA_VERSION, "T1", "D1", "S1", "NIFTY", "bull_call_spread", "PAPER", "OPEN", "now", legs, 15.72, None, None, 50, 50)
    p.update_pnl({"B": 40.0, "S": 20.0})
    assert p.metadata["entry_spread_value"] == 15.72
    assert p.metadata["current_spread_value"] == 20.0
    assert p.metadata["spread_qty"] == 50
    assert p.unrealized_pnl == 214.0
    assert p.metadata["pnl_reliability"] == "OK"
