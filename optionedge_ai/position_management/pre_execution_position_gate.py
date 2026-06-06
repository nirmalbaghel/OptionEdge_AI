from __future__ import annotations

from typing import Any, Iterable, List

from .active_position_index import ActivePositionIndex
from .duplicate_trade_guard import DuplicateTradeGuard, DuplicateGuardDecision
from .trade_signature_builder import TradeSignatureBuilder
from optionedge_ai.execution.paper_trade_lifecycle_truth import PaperTradeLifecycleTruth


class PreExecutionPositionGate:
    """Single entry point for all pre-execution position/exposure checks.

    v11.28.103 adds a paper/live lifecycle safety precheck: an existing open
    position with missing protection/fill/SL/target verification blocks new
    entries before duplicate/capital gates. This prevents silently compounding
    risk when the lifecycle truth layer says an open trade is unsafe.
    """

    def __init__(self, settings: Any):
        self.duplicate_guard = DuplicateTradeGuard(settings)
        self.lifecycle_truth = PaperTradeLifecycleTruth(settings)
        self.builder = TradeSignatureBuilder()

    def evaluate(self, plan: Any, open_positions: Iterable[Any]) -> DuplicateGuardDecision:
        positions = list(open_positions or [])
        unsafe: List[dict] = []
        for p in positions:
            reason = self.lifecycle_truth.unsafe_open_position_reason(p)
            if reason:
                unsafe.append({
                    "trade_id": getattr(p, "trade_id", ""),
                    "decision_id": getattr(p, "decision_id", ""),
                    "instrument": getattr(p, "instrument", ""),
                    "status": getattr(p, "status", ""),
                    "reason": reason,
                })
        if unsafe:
            details = self.builder.build_from_plan(plan)
            return DuplicateGuardDecision(
                approved=False,
                status="BLOCKED",
                reason="UNSAFE_OPEN_POSITION_PROTECTION_STATE",
                severity="CRITICAL",
                trade_signature=details.trade_signature,
                exposure_signature=details.exposure_signature,
                direction=details.direction,
                strategy_family=details.strategy_family,
                matched_trade_id=str(unsafe[0].get("trade_id", "")),
                matched_instrument=str(unsafe[0].get("instrument", "")),
                matched_status=str(unsafe[0].get("status", "")),
                diagnostics={"unsafe_open_positions": unsafe, **details.to_dict()},
            )
        return self.duplicate_guard.evaluate(plan, ActivePositionIndex(positions))
