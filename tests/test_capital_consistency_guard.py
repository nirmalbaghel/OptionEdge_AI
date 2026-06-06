from __future__ import annotations

from dataclasses import dataclass

from optionedge_ai.contracts.enums import OptionType, TransactionType
from optionedge_ai.contracts.models import OptionLeg, ExecutionPlan, EntrySignal, RiskRewardResult
from optionedge_ai.contracts.enums import TradingMode, OrderType
from optionedge_ai.execution.capital_consistency_guard import CapitalConsistencyGuard


@dataclass
class Decision:
    requested_quantity: int = 100
    approved_quantity: int = 50
    approved_lots: int = 1


def plan(qty: int) -> ExecutionPlan:
    legs = [
        OptionLeg("NIFTY", "2026-05-28", 22000, OptionType.CE, TransactionType.BUY, qty, price=10, tradingsymbol="NIFTYCE", lot_size=50),
        OptionLeg("NIFTY", "2026-05-28", 22100, OptionType.CE, TransactionType.SELL, qty, price=5, tradingsymbol="NIFTYCE2", lot_size=50),
    ]
    return ExecutionPlan(TradingMode.PAPER, "bull_call_spread", "NIFTY", legs, OrderType.LIMIT, "MIS", EntrySignal(True, "LIMIT", 1, 0.5, 2, None, "ok"), RiskRewardResult(100, 50, 2, [], 0.55, 10, True, "ok"))


def test_capital_consistency_blocks_unresized_plan():
    result = CapitalConsistencyGuard().evaluate(plan(100), plan(100), Decision())
    assert not result.approved
    assert any("EXEC_QTY_NOT_APPROVED_QTY" in r for r in result.reasons)


def test_capital_consistency_allows_approved_resized_plan():
    result = CapitalConsistencyGuard().evaluate(plan(100), plan(50), Decision())
    assert result.approved
