from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List
from uuid import uuid4

from optionedge_ai.contracts.models import ExecutionPlan, PortfolioRiskSnapshot
from optionedge_ai.contracts.enums import TransactionType


@dataclass(frozen=True)
class PositionLimitResult:
    schema_version: str
    decision_id: str
    trade_id: str
    snapshot_id: str
    timestamp: str
    approved: bool
    severity: str
    reasons: List[str] = field(default_factory=list)
    metrics: Dict[str, Any] = field(default_factory=dict)


class LivePositionLimitEnforcer:
    """Continuous live position limit enforcement using broker positions.

    This validates both existing broker exposure and proposed execution plan.
    It is separate from pre-trade RR checks because live broker state can change
    outside this process due to manual orders, broker retries or recovery actions.
    """

    SCHEMA_VERSION = "5.0.0"

    def __init__(self, broker: Any, settings: Any):
        self.broker = broker
        self.settings = settings

    def evaluate_current(self, decision_id: str = "") -> PositionLimitResult:
        return self._evaluate(None, decision_id)

    def evaluate_plan(self, plan: ExecutionPlan) -> PositionLimitResult:
        return self._evaluate(plan, plan.decision_id)

    def _evaluate(self, plan: ExecutionPlan | None, decision_id: str) -> PositionLimitResult:
        reasons: List[str] = []
        metrics: Dict[str, Any] = {}
        positions = self._positions()
        active_positions = [p for p in positions if int(float(p.get("quantity", 0) or 0)) != 0]
        metrics["broker_open_positions"] = len(active_positions)
        metrics["broker_positions"] = active_positions

        max_open = int(self.settings.get("risk.max_open_positions", 2))
        if len(active_positions) > max_open:
            reasons.append(f"Open broker positions {len(active_positions)} exceed max_open_positions {max_open}")

        max_lots = int(self.settings.get("risk.max_lots_per_trade", 1))
        max_short_qty = int(self.settings.get("risk.max_short_option_quantity", max_lots * 1000000))
        if plan:
            proposed_qty = sum(abs(int(l.quantity)) for l in plan.legs)
            short_qty = sum(abs(int(l.quantity)) for l in plan.legs if l.transaction == TransactionType.SELL)
            metrics["proposed_total_quantity"] = proposed_qty
            metrics["proposed_short_quantity"] = short_qty
            # Quantity here is exchange quantity, not lot count. Lot size validation can be added once lot metadata exists.
            if max_short_qty > 0 and short_qty > max_short_qty:
                reasons.append(f"Proposed short quantity {short_qty} exceeds max_short_option_quantity {max_short_qty}")

        margin = self._margins()
        metrics["margin"] = margin
        try:
            equity = margin.get("equity", {}) if isinstance(margin, dict) else {}
            available = float((equity.get("available") or {}).get("live_balance") or 0)
            used = float((equity.get("utilised") or {}).get("debits") or 0)
            metrics["margin_available"] = available
            metrics["margin_used"] = used
            max_util_pct = float(self.settings.get("risk.max_margin_utilization_pct", 80.0))
            if available + used > 0 and (used / (available + used)) * 100 > max_util_pct:
                reasons.append(f"Margin utilization exceeds {max_util_pct}%")
        except Exception as exc:
            reasons.append(f"Unable to validate margins safely: {exc!r}")

        approved = not reasons
        return PositionLimitResult(self.SCHEMA_VERSION, decision_id, "", str(uuid4()), datetime.now().isoformat(), approved, "OK" if approved else "FATAL", reasons, metrics)

    def portfolio_snapshot(self) -> PortfolioRiskSnapshot:
        positions = self._positions()
        open_positions = sum(1 for p in positions if int(float(p.get("quantity", 0) or 0)) != 0)
        pnl = 0.0
        for p in positions:
            try:
                pnl += float(p.get("pnl", 0) or 0)
            except Exception:
                pass
        margin = self._margins()
        available = 0.0
        used = 0.0
        try:
            equity = margin.get("equity", {}) if isinstance(margin, dict) else {}
            available = float((equity.get("available") or {}).get("live_balance") or 0)
            used = float((equity.get("utilised") or {}).get("debits") or 0)
        except Exception:
            pass
        return PortfolioRiskSnapshot(margin_used=used, margin_available=available, open_positions=open_positions, daily_pnl=pnl)

    def _positions(self) -> List[Dict[str, Any]]:
        try:
            return list(self.broker.positions())
        except Exception:
            return []

    def _margins(self) -> Dict[str, Any]:
        try:
            return dict(self.broker.margins())
        except Exception:
            return {}
