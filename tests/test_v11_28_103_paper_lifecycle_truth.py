from datetime import date, timedelta

from optionedge_ai.contracts.enums import OptionType, TransactionType, TradingMode, OrderType
from optionedge_ai.contracts.models import OptionLeg, RiskRewardResult, EntrySignal, ExecutionPlan, ExitPlan
from optionedge_ai.execution.paper_executor import PaperExecutor
from optionedge_ai.position_management.position_lifecycle_tracker import PositionLifecycleTracker
from optionedge_ai.position_management.pre_execution_position_gate import PreExecutionPositionGate
from optionedge_ai.risk.capital.capital_config import CapitalConfig
from optionedge_ai.risk.capital.paper_wallet_provider import PaperWalletProvider


class DummySettings:
    def __init__(self, data=None):
        self.data = data or {}
    def get(self, key, default=None):
        return self.data.get(key, default)


def _legs(qty=50, price=True):
    exp = str(date.today() + timedelta(days=7))
    return [
        OptionLeg("NIFTY", exp, 100, OptionType.PE, TransactionType.BUY, qty, 11.0 if price else None, tradingsymbol="NIFTY100PE", lot_size=50),
        OptionLeg("NIFTY", exp, 50, OptionType.PE, TransactionType.SELL, qty, 5.0 if price else None, tradingsymbol="NIFTY50PE", lot_size=50),
    ]


def _plan(*, approved_truth=True, qty=50, price=True):
    rr = RiskRewardResult(
        max_profit=2200,
        max_loss=300,
        rr_ratio=2.0,
        breakevens=[],
        probability_of_profit=0.55,
        expected_value=200,
        approved=True,
        reason="OK",
        scenario_report={"executable_spread_truth": {"executable": approved_truth, "reject_reasons": [] if approved_truth else ["EXECUTABLE_PRICE_MISSING"]}},
    )
    return ExecutionPlan(
        mode=TradingMode.PAPER,
        strategy_name="bear_put_spread",
        instrument="NIFTY",
        legs=_legs(qty=qty, price=price),
        order_type=OrderType.LIMIT,
        product="MIS",
        entry=EntrySignal(True, "MARKET", None, None, None, None, "OK"),
        risk_reward=rr,
        exit_plan=ExitPlan(),
        decision_id="DEC-103",
    )


def test_paper_entry_requires_approved_executable_spread_truth():
    result = PaperExecutor(DummySettings()).execute(_plan(approved_truth=False))
    assert result.status == "PAPER_REJECTED"
    assert result.quantity == 0
    assert result.protection_status == "MISSING"
    assert "PAPER_ENTRY_REQUIRES_APPROVED_EXECUTABLE_SPREAD_TRUTH" in result.lifecycle_diagnostics["rejection_codes"]


def test_paper_open_persists_leg_truth_and_protection_fields():
    result = PaperExecutor(DummySettings()).execute(_plan())
    assert result.status == "PAPER_OPEN"
    assert result.entry_spread_value == 6.0
    assert result.capital_blocked == 300.0
    assert result.quantity == 50
    assert result.requested_quantity == result.approved_quantity == result.final_trade_quantity == 50
    assert result.protection_status == "ATTACHED"
    assert result.fill_verified == "YES"
    assert result.sl_verified == "YES"
    assert result.target_verified == "YES"
    assert result.leg_details and result.leg_details[0]["tradingsymbol"] == "NIFTY100PE"


def test_position_tracker_rebuilds_open_paper_position_and_wallet_blocks_capital(tmp_path):
    settings = DummySettings({
        "position_management.state_path": str(tmp_path / "open_positions.json"),
        "position_management.events_path": str(tmp_path / "events.jsonl"),
    })
    result = PaperExecutor(settings).execute(_plan())
    tracker = PositionLifecycleTracker(settings)
    position = tracker.record_open_from_trade(result)
    assert position is not None
    assert position.metadata["capital_blocked"] == 300.0
    assert position.metadata["open_closed_truth"] == "PAPER_OPEN_UNBOOKED"
    reloaded = PositionLifecycleTracker(settings).load_open_positions()
    assert len(reloaded) == 1
    wallet = PaperWalletProvider(CapitalConfig(starting_capital=10000, paper_wallet_state_path=str(tmp_path / "wallet.json")), tracker)
    snapshot = wallet.get_wallet_snapshot()
    assert snapshot.blocked_capital == 300.0
    assert snapshot.available_capital == 9700.0


def test_stale_or_missing_quote_marks_pnl_warning_not_final(tmp_path):
    settings = DummySettings({
        "position_management.state_path": str(tmp_path / "open_positions.json"),
        "position_management.events_path": str(tmp_path / "events.jsonl"),
    })
    tracker = PositionLifecycleTracker(settings)
    pos = tracker.record_open_from_trade(PaperExecutor(settings).execute(_plan()))
    pos.update_pnl({})
    assert pos.metadata["pnl_reliability"] in {"WARNING", "INVALID"}
    assert pos.metadata["price_status"] in {"STALE_LAST_KNOWN", "LIVE_PRICE_MISSING", "ZERO_LTP_IGNORED", "CROSSED_OR_STALE_LTP"}


def test_protection_missing_blocks_new_trade_before_execution(tmp_path):
    settings = DummySettings({
        "position_management.state_path": str(tmp_path / "open_positions.json"),
        "position_management.events_path": str(tmp_path / "events.jsonl"),
    })
    tracker = PositionLifecycleTracker(settings)
    pos = tracker.record_open_from_trade(PaperExecutor(settings).execute(_plan()))
    pos.metadata["protection_status"] = "MISSING"
    tracker.save_open_positions([pos])
    gate = PreExecutionPositionGate(settings).evaluate(_plan(), tracker.load_open_positions())
    assert gate.approved is False
    assert gate.reason == "UNSAFE_OPEN_POSITION_PROTECTION_STATE"
    assert gate.diagnostics["unsafe_open_positions"][0]["reason"].startswith("PROTECTION_STATUS_UNSAFE")


def test_spread_collapse_exit_books_closed_trade_and_releases_capital(tmp_path):
    settings = DummySettings({
        "position_management.state_path": str(tmp_path / "open_positions.json"),
        "position_management.events_path": str(tmp_path / "events.jsonl"),
    })
    tracker = PositionLifecycleTracker(settings)
    pos = tracker.record_open_from_trade(PaperExecutor(settings).execute(_plan()))
    closed = tracker.apply_exit_fill(pos.trade_id, pos.open_quantity, 0.5, "SPREAD_VALUE_COLLAPSE")
    assert closed.status in {"CLOSED", "PAPER_CLOSED"}
    assert closed.open_quantity == 0
    assert closed.metadata["open_closed_truth"] == "PAPER_CLOSED_BOOKED"
    assert closed.metadata["capital_released"] == 300.0
    assert closed.metadata["exit_reason"] == "SPREAD_VALUE_COLLAPSE"
    assert tracker.load_open_positions() == []


def test_invalid_lifecycle_transition_is_rejected_and_logged(tmp_path):
    settings = DummySettings({
        "position_management.state_path": str(tmp_path / "open_positions.json"),
        "position_management.events_path": str(tmp_path / "events.jsonl"),
    })
    tracker = PositionLifecycleTracker(settings)
    pos = tracker.record_open_from_trade(PaperExecutor(settings).execute(_plan()))
    assert tracker.validate_transition("PAPER_CLOSED", "PAPER_OPEN") is False
    tracker.reject_invalid_transition(pos, "PAPER_OPEN", "Cannot reopen closed paper trade")
    assert "INVALID_LIFECYCLE_TRANSITION" in (tmp_path / "events.jsonl").read_text()
