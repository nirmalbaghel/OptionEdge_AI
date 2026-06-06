from datetime import date, datetime

from optionedge_ai.institutional_proof.reconciliation_hard_gate import InstitutionalReconciliationGate
from optionedge_ai.institutional_proof.startup_position_reconciler import StartupPositionReconciliationRepair
from optionedge_ai.position_management.models import ManagedPosition, PositionLegState
from optionedge_ai.position_management.position_lifecycle_tracker import PositionLifecycleTracker
from optionedge_ai.state_store.state_store import JsonStateStore


class Settings:
    def __init__(self, data=None):
        self.data = data or {}
    def get(self, key, default=None):
        return self.data.get(key, default)


class FlatBroker:
    def positions(self):
        return []
    def orders(self):
        return []


class BrokerWithLiveQty:
    def positions(self):
        return [{"tradingsymbol": "NIFTY26MAY24100CE", "quantity": 50, "exchange": "NFO", "product": "MIS", "average_price": 1.0}]
    def orders(self):
        return []


def _position(mode="PAPER", expiry="2026-05-26", trade_id="T1"):
    legs = [
        PositionLegState("L1", "NIFTY", expiry, 24100, "CE", "BUY", 50, 50, 34.2, 0.2, tradingsymbol="NIFTY26MAY24100CE", lot_size=50),
        PositionLegState("L2", "NIFTY", expiry, 24150, "CE", "SELL", 50, 50, 18.48, 0.15, tradingsymbol="NIFTY26MAY24150CE", lot_size=50),
    ]
    return ManagedPosition(
        schema_version="7.4.3", trade_id=trade_id, decision_id="D1", snapshot_id="S1", instrument="NIFTY",
        strategy="bull_call_spread", mode=mode, status="OPEN", entry_time=datetime.now().isoformat(),
        legs=legs, entry_price=15.72, stop_loss=10.0, target=35.0, initial_quantity=50, open_quantity=50,
        realized_pnl=0.0, unrealized_pnl=-786.0, net_pnl=-786.0,
    )


def test_expired_paper_position_is_auto_closed_and_removed_from_open_store(tmp_path):
    tracker = PositionLifecycleTracker(Settings({
        "position_management.state_path": str(tmp_path / "open_positions.json"),
        "position_management.events_path": str(tmp_path / "position_events.jsonl"),
    }))
    state = JsonStateStore(str(tmp_path / "runtime_state.json"))
    tracker.save_open_positions([_position("PAPER")])
    repair = StartupPositionReconciliationRepair(Settings({}), tracker, FlatBroker(), state)

    result = repair.repair(now=date(2026, 5, 27))

    assert result.status == "REPAIRED"
    assert result.repaired_count == 1
    assert tracker.load_open_positions() == []
    assert (tmp_path / "position_events.jsonl").read_text(encoding="utf-8").count("EXPIRED_POSITION_AUTO_RECONCILED") == 1


def test_live_expired_position_with_broker_quantity_is_not_auto_removed(tmp_path):
    tracker = PositionLifecycleTracker(Settings({
        "position_management.state_path": str(tmp_path / "open_positions.json"),
        "position_management.events_path": str(tmp_path / "position_events.jsonl"),
    }))
    tracker.save_open_positions([_position("LIVE")])
    repair = StartupPositionReconciliationRepair(Settings({}), tracker, BrokerWithLiveQty(), None)

    result = repair.repair(now=date(2026, 5, 27))

    assert result.status == "UNRESOLVED"
    assert result.blocked_count == 1
    assert len(tracker.load_open_positions()) == 1


def test_hard_gate_does_not_compare_paper_positions_to_broker_by_default():
    gate = InstitutionalReconciliationGate(FlatBroker(), Settings({}))
    result = gate.evaluate([_position("PAPER")])

    assert result.approved is True
    assert result.status == "SYNCED"
    assert result.expected_symbols == []
    assert not any("EXPECTED_POSITION_MISSING_AT_BROKER" in m for m in result.mismatches)


def test_hard_gate_still_fails_closed_for_live_missing_broker_position():
    gate = InstitutionalReconciliationGate(FlatBroker(), Settings({}))
    result = gate.evaluate([_position("LIVE", expiry="2026-05-28")])

    assert result.approved is False
    assert result.status == "DESYNC_BLOCK"
    assert any("EXPECTED_POSITION_MISSING_AT_BROKER" in m for m in result.mismatches)
