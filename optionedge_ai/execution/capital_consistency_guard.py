from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List


@dataclass(frozen=True)
class CapitalConsistencyResult:
    approved: bool
    reason: str
    reasons: List[str] = field(default_factory=list)
    diagnostics: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "approved": self.approved,
            "reason": self.reason,
            "reasons": list(self.reasons),
            "diagnostics": dict(self.diagnostics),
        }


class CapitalConsistencyGuard:
    """Fail-closed audit between capital approval and executable plan.

    Prevents the historical mismatch where requested/approved/trade/open leg
    quantity can diverge after resizing. A plan may proceed only if every leg is
    resized to the approved quantity and remains lot-size aligned.
    """

    def evaluate(self, original_plan: Any, executable_plan: Any, capital_decision: Any) -> CapitalConsistencyResult:
        reasons: List[str] = []
        requested_qty = int(getattr(capital_decision, "requested_quantity", 0) or 0)
        approved_qty = int(getattr(capital_decision, "approved_quantity", 0) or 0)
        approved_lots = int(getattr(capital_decision, "approved_lots", 0) or 0)
        original_quantities = [int(getattr(l, "quantity", 0) or 0) for l in (getattr(original_plan, "legs", []) or [])]
        executable_quantities = [int(getattr(l, "quantity", 0) or 0) for l in (getattr(executable_plan, "legs", []) or [])]
        lot_sizes = [int(getattr(l, "lot_size", 0) or 0) for l in (getattr(executable_plan, "legs", []) or []) if int(getattr(l, "lot_size", 0) or 0) > 0]
        diagnostics = {
            "requested_quantity": requested_qty,
            "approved_quantity": approved_qty,
            "approved_lots": approved_lots,
            "original_leg_quantities": original_quantities,
            "executable_leg_quantities": executable_quantities,
            "lot_sizes": lot_sizes,
        }
        if not executable_quantities:
            reasons.append("CAPITAL_CONSISTENCY_NO_EXECUTABLE_LEGS")
        if approved_qty <= 0:
            reasons.append("CAPITAL_CONSISTENCY_APPROVED_QTY_ZERO")
        if executable_quantities and len(set(executable_quantities)) != 1:
            reasons.append(f"CAPITAL_CONSISTENCY_LEG_QTY_MISMATCH: {executable_quantities}")
        if executable_quantities and approved_qty > 0 and any(q != approved_qty for q in executable_quantities):
            reasons.append(f"CAPITAL_CONSISTENCY_EXEC_QTY_NOT_APPROVED_QTY: exec={executable_quantities}, approved={approved_qty}")
        if requested_qty and approved_qty > requested_qty:
            reasons.append(f"CAPITAL_CONSISTENCY_APPROVED_GT_REQUESTED: approved={approved_qty}, requested={requested_qty}")
        if lot_sizes and approved_lots > 0:
            for lot in lot_sizes:
                if approved_qty != approved_lots * lot:
                    reasons.append(f"CAPITAL_CONSISTENCY_LOT_MATH_FAIL: approved_qty={approved_qty}, approved_lots={approved_lots}, lot_size={lot}")
        approved = not reasons
        return CapitalConsistencyResult(approved, "CAPITAL_CONSISTENCY_APPROVED" if approved else reasons[0], reasons, diagnostics)
