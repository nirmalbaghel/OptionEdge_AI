from datetime import date, datetime
from pathlib import Path

from optionedge_ai.contracts.enums import OptionType, TransactionType
from optionedge_ai.contracts.models import OptionLeg, TradeLogRecord
from optionedge_ai.position_management.exit_order_router import ExitOrderRouter
from optionedge_ai.position_management.models import ExitAction, ManagedPosition, PositionLegState
from optionedge_ai.position_management.position_lifecycle_tracker import PositionLifecycleTracker
from optionedge_ai.institutional_live_safety.order_lifecycle_state_machine import OrderLifecycleStateMachine


class Settings:
    def __init__(self, data=None):
        self.data = data or {}
    def get(self, key, default=None):
        return self.data.get(key, default)


def _position(qty=30, mode="LIVE"):
    legs = [
        PositionLegState("L1", "BANKNIFTY", "2026-05-26", 55000, "CE", "BUY", qty, qty, 100.0, 100.0, tradingsymbol="BANKNIFTY26MAY55000CE", lot_size=30),
        PositionLegState("L2", "BANKNIFTY", "2026-05-26", 55100, "CE", "SELL", qty, qty, 70.0, 70.0, tradingsymbol="BANKNIFTY26MAY55100CE", lot_size=30),
    ]
    return ManagedPosition(
        schema_version="1", trade_id="T1", decision_id="D1", snapshot_id="S1", instrument="BANKNIFTY",
        strategy="bull_call_spread", mode=mode, status="OPEN", entry_time=datetime.now().isoformat(),
        legs=legs, entry_price=30.0, stop_loss=10.0, target=60.0, initial_quantity=qty, open_quantity=qty,
    )


def _action(qty=30):
    return ExitAction("A1", "T1", "D1", "BANKNIFTY", "FULL_EXIT", "MANUAL", 100.0, qty, "test exit", "HIGH")


def test_live_multileg_exit_sends_exit_qty_per_leg_not_shared_bucket():
    sent = []
    class Broker:
        def place_raw_order(self, **kwargs):
            sent.append(kwargs)
            return f"OID{len(sent)}"
        def orders(self):
            return [{"order_id": f"OID{i+1}", "status": "COMPLETE", "filled_quantity": 30, "quantity": 30, "average_price": 1.0} for i in range(len(sent))]

    router = ExitOrderRouter(Broker(), Settings({"execution.allow_real_orders": True, "execution.dry_run_live_orders": False, "partial_exit.exit_fill_timeout_seconds": 0}))
    result = router.route(_position(30, "LIVE"), _action(30))
    assert result.status == "LIVE_EXIT_FILLED_CONFIRMED"
    assert len(sent) == 2
    assert [o["quantity"] for o in sent] == [30, 30]
    assert [o["transaction_type"] for o in sent] == ["SELL", "BUY"]
    assert [o["order_type"] for o in sent] == ["LIMIT", "LIMIT"]
    assert [o["price"] for o in sent] == [100.0, 70.0]


def test_live_exit_without_broker_confirmation_is_not_booked_as_sent_success():
    class Broker:
        def place_raw_order(self, **kwargs):
            return "OID1"
        def orders(self):
            return []
    router = ExitOrderRouter(Broker(), Settings({"execution.allow_real_orders": True, "execution.dry_run_live_orders": False, "partial_exit.exit_fill_timeout_seconds": 0}))
    result = router.route(_position(30, "LIVE"), _action(30))
    assert result.status in {"LIVE_EXIT_REJECTED", "LIVE_EXIT_PARTIAL"}
    assert result.status != "LIVE_EXIT_SENT"


def test_live_exit_market_order_is_blocked_by_compliance_guard():
    sent = []
    class Broker:
        def place_raw_order(self, **kwargs):
            sent.append(kwargs)
            return "OID1"
        def orders(self):
            return []

    router = ExitOrderRouter(Broker(), Settings({
        "execution.allow_real_orders": True,
        "execution.dry_run_live_orders": False,
        "partial_exit.exit_order_type": "MARKET",
        "partial_exit.exit_fill_timeout_seconds": 0,
    }))
    result = router.route(_position(30, "LIVE"), _action(30))
    assert result.status == "LIVE_EXIT_REJECTED"
    assert sent == []
    assert "MARKET_ORDER_BLOCKED_FOR_ALGO" in str(result.metadata["failures"])


def test_apply_exit_fill_uses_current_spread_and_reduces_every_leg(tmp_path):
    tracker = PositionLifecycleTracker(Settings({
        "position_management.state_path": str(tmp_path / "open_positions.json"),
        "position_management.events_path": str(tmp_path / "position_events.jsonl"),
    }))
    p = _position(30, "PAPER")
    tracker.save_open_positions([p])
    updated = tracker.apply_exit_fill("T1", 30, 5.0, "spread stop")
    assert updated.status == "CLOSED"
    assert updated.open_quantity == 0
    assert updated.realized_pnl == -750.0  # (5 - 30) * 30
    assert all(leg.open_quantity == 0 for leg in updated.legs)


def test_partial_exit_reduces_leg_open_quantities_proportionally(tmp_path):
    tracker = PositionLifecycleTracker(Settings({
        "position_management.state_path": str(tmp_path / "open_positions.json"),
        "position_management.events_path": str(tmp_path / "position_events.jsonl"),
    }))
    p = _position(60, "PAPER")
    tracker.save_open_positions([p])
    updated = tracker.apply_exit_fill("T1", 30, 40.0, "partial")
    assert updated.status == "PARTIALLY_CLOSED"
    assert updated.open_quantity == 30
    assert [leg.open_quantity for leg in updated.legs] == [30, 30]


def test_target_without_sl_no_longer_counts_as_safe_protection():
    out = OrderLifecycleStateMachine().evaluate(
        executions=[], orders=[], positions=[{
            "trade_id": "T1", "instrument": "NIFTY", "strategy": "bull_call_spread", "status": "PAPER_OPEN",
            "qty": 65, "target_order_id": "TARGET-ONLY", "timestamp": datetime.now().isoformat(),
        }], symbol="NIFTY")
    row = out["orders"][0]
    assert row["target_verified"] == "YES"
    assert row["sl_verified"] == "NO"
    assert row["protection_status"] == "MISSING"
    assert row["risk_status"] == "BLOCK"
