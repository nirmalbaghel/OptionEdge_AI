from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from optionedge_ai.contracts.enums import TradingMode, TransactionType, OptionType, OrderType
from optionedge_ai.contracts.models import OptionLeg, ExecutionPlan, EntrySignal, RiskRewardResult
from optionedge_ai.position_management.trade_signature_builder import TradeSignatureBuilder
from optionedge_ai.position_management.active_position_index import ActivePositionIndex
from optionedge_ai.position_management.duplicate_trade_guard import DuplicateTradeGuard


class DummySettings:
    def __init__(self, tmp_path: Path):
        self.tmp_path = tmp_path
    def get(self, key, default=None):
        values = {
            "duplicate_trade_guard.enabled": True,
            "duplicate_trade_guard.audit_path": str(self.tmp_path / "guard.jsonl"),
            "duplicate_trade_guard.block_exact_duplicate_legs": True,
            "duplicate_trade_guard.block_same_strategy_same_instrument": True,
            "duplicate_trade_guard.block_same_direction_same_instrument": True,
            "duplicate_trade_guard.block_opposite_direction_when_position_open": True,
            "duplicate_trade_guard.allow_pyramiding": False,
            "duplicate_trade_guard.allow_add_to_winner": False,
            "duplicate_trade_guard.same_signal_cooldown_seconds": 0,
            "duplicate_trade_guard.max_open_trades_per_instrument": 1,
            "duplicate_trade_guard.max_open_trades_total": 2,
        }
        return values.get(key, default)


def plan(strategy="bear_put_spread"):
    legs = [
        OptionLeg("BANKNIFTY", "2026-05-26", 53700, OptionType.PE, TransactionType.BUY, 15, 300.0, tradingsymbol="BANKNIFTY26MAY53700PE"),
        OptionLeg("BANKNIFTY", "2026-05-26", 53400, OptionType.PE, TransactionType.SELL, 15, 180.0, tradingsymbol="BANKNIFTY26MAY53400PE"),
    ]
    return ExecutionPlan(
        mode=TradingMode.PAPER,
        strategy_name=strategy,
        instrument="BANKNIFTY",
        legs=legs,
        order_type=OrderType.LIMIT,
        product="MIS",
        entry=EntrySignal(True, "LIMIT", 120.0, 80.0, 180.0, None, "test"),
        risk_reward=RiskRewardResult(1000, 500, 2.0, [], 0.55, 100, True, "ok"),
        decision_id="DEC-1",
    )


def test_trade_signature_deterministic():
    b = TradeSignatureBuilder()
    assert b.build_from_plan(plan()).trade_signature == b.build_from_plan(plan()).trade_signature
    assert b.build_from_plan(plan()).direction == "BEARISH"


def test_duplicate_guard_blocks_existing_exact_position(tmp_path):
    p = plan()
    sig = TradeSignatureBuilder().build_from_plan(p)
    existing = {
        "trade_id": "TRD-1",
        "decision_id": "DEC-OLD",
        "instrument": "BANKNIFTY",
        "strategy": "bear_put_spread",
        "mode": "PAPER",
        "status": "OPEN",
        "open_quantity": 15,
        "trade_signature": sig.trade_signature,
        "exposure_signature": sig.exposure_signature,
        "direction": sig.direction,
        "strategy_family": sig.strategy_family,
        "legs": [],
        "metadata": sig.to_dict(),
    }
    decision = DuplicateTradeGuard(DummySettings(tmp_path)).evaluate(p, ActivePositionIndex([existing]))
    assert not decision.approved
    assert decision.reason in {"DUPLICATE_OPEN_TRADE", "MAX_OPEN_TRADES_PER_INSTRUMENT_REACHED", "SAME_STRATEGY_ALREADY_OPEN", "SAME_DIRECTION_EXPOSURE_ALREADY_OPEN"}


def test_duplicate_guard_allows_when_no_open_position(tmp_path):
    decision = DuplicateTradeGuard(DummySettings(tmp_path)).evaluate(plan(), ActivePositionIndex([]))
    assert decision.approved
