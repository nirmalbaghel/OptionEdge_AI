from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List
from optionedge_ai.contracts.models import ExecutionPlan, SCHEMA_VERSION
from optionedge_ai.execution.restricted_live_dry_run import RestrictedLiveDryRunReadiness, RestrictedLiveDryRunReport

@dataclass(frozen=True)
class DryRunValidationReport:
    schema_version: str
    timestamp: str
    decision_id: str
    status: str
    simulated_orders: List[Dict[str, Any]] = field(default_factory=list)
    reasons: List[str] = field(default_factory=list)

class LiveDryRunValidator:
    """Builds a full live-order preview without sending broker orders."""
    def build_report(self, plan: ExecutionPlan) -> DryRunValidationReport:
        orders = []
        reasons = []
        for leg in plan.legs:
            if not leg.tradingsymbol:
                reasons.append(f"Unresolved {leg.symbol_hint}")
            orders.append({
                "exchange": leg.exchange,
                "tradingsymbol": leg.tradingsymbol,
                "transaction": leg.transaction.value if hasattr(leg.transaction, 'value') else str(leg.transaction),
                "quantity": leg.quantity,
                "order_type": plan.order_type.value if hasattr(plan.order_type, 'value') else str(plan.order_type),
                "product": plan.product,
                "price": leg.price,
            })
        return DryRunValidationReport(SCHEMA_VERSION, datetime.now().isoformat(), plan.decision_id, "READY" if not reasons else "BLOCKED", orders, reasons)


    def build_restricted_report(self, *, plan: ExecutionPlan, broker: Any, internal_positions=None, data_truth_safe: bool = True, capital_truth_safe: bool = True, kill_switch_decision: Any = None) -> RestrictedLiveDryRunReport:
        """Build a fail-closed restricted LIVE dry-run readiness report.

        This never calls broker.place_order; it reads broker truth, builds an
        order preview, validates protection preview, and returns dashboard/report
        friendly evidence.
        """
        return RestrictedLiveDryRunReadiness().evaluate(
            plan=plan,
            broker=broker,
            internal_positions=internal_positions or [],
            data_truth_safe=data_truth_safe,
            capital_truth_safe=capital_truth_safe,
            kill_switch_decision=kill_switch_decision,
        )
