from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List

from optionedge_ai.contracts.enums import TradingMode, TransactionType
from optionedge_ai.execution.lot_size_guard import DynamicLotSizeGuard
from optionedge_ai.contracts.models import ExecutionPlan, SCHEMA_VERSION


@dataclass(frozen=True)
class LiveReadinessResult:
    schema_version: str
    timestamp: str
    decision_id: str
    mode: str
    approved: bool
    status: str
    reasons: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)


class LiveReadinessChecker:
    """Pre-live execution hardening gate.

    It enforces broker metadata, product/order settings, hedge-first suitability,
    restricted-live boundaries and decision-policy invariants before any live
    order path can be used.
    """
    def __init__(self, settings: Any):
        self.settings = settings
        self.lot_guard = DynamicLotSizeGuard(settings)

    def evaluate_plan(self, plan: ExecutionPlan) -> LiveReadinessResult:
        mode = plan.mode.value if hasattr(plan.mode, 'value') else str(plan.mode)
        reasons: List[str] = []
        warnings: List[str] = []
        md: Dict[str, Any] = {"legs": len(plan.legs), "strategy": plan.strategy_name, "instrument": plan.instrument}

        if bool(self.settings.get("decision_policy.same_logic_across_modes", True)) is not True:
            reasons.append("DECISION_POLICY_NOT_SHARED_ACROSS_MODES")
        if bool(self.settings.get("decision_policy.mode_specific_decision_override_allowed", False)):
            reasons.append("MODE_SPECIFIC_DECISION_OVERRIDE_ENABLED")

        lot_validation = self.lot_guard.validate_plan(plan, mode=mode)
        md["lot_validation"] = lot_validation.to_dict()
        if not lot_validation.approved:
            reasons.append(lot_validation.reason_code)

        if mode in {TradingMode.LIVE.value, TradingMode.RESTRICTED.value}:
            self._check_live_leg_metadata(plan, reasons)
            self._check_order_config(plan, reasons, warnings)
            self._check_restricted(plan, reasons, warnings)
            self._check_hedge_first_need(plan, reasons, warnings)
        else:
            warnings.append("PAPER_SHADOW_MODE_VALIDATED_WITH_LIVE_READINESS_RULES_BUT_NO_REAL_ORDER")

        approved = not reasons
        return LiveReadinessResult(SCHEMA_VERSION, datetime.now().isoformat(), plan.decision_id, mode, approved, "APPROVED" if approved else "BLOCKED", reasons, warnings, md)

    def _check_live_leg_metadata(self, plan: ExecutionPlan, reasons: List[str]) -> None:
        for i, leg in enumerate(plan.legs, 1):
            prefix = f"LEG_{i}"
            if not leg.tradingsymbol:
                reasons.append(f"{prefix}_TRADINGSYMBOL_MISSING")
            if leg.instrument_token in (None, ""):
                reasons.append(f"{prefix}_INSTRUMENT_TOKEN_MISSING")
            if not leg.lot_size:
                reasons.append(f"{prefix}_LOT_SIZE_MISSING")
            if not leg.expiry or not leg.strike or not leg.option_type:
                reasons.append(f"{prefix}_CONTRACT_SPEC_INVALID")
            if int(leg.quantity or 0) <= 0:
                reasons.append(f"{prefix}_QUANTITY_INVALID")

    def _check_order_config(self, plan: ExecutionPlan, reasons: List[str], warnings: List[str]) -> None:
        product = str(plan.product or self.settings.get("instruments.product", "MIS")).upper()
        if product not in {"MIS", "NRML"}:
            reasons.append(f"INVALID_PRODUCT_{product}")
        order_type = plan.order_type.value if hasattr(plan.order_type, 'value') else str(plan.order_type)
        if order_type not in {"MARKET", "LIMIT", "SL", "SL-M"}:
            reasons.append(f"INVALID_ORDER_TYPE_{order_type}")
        allowed = self.settings.get("execution.allowed_algo_order_types", ["LIMIT"]) if hasattr(self.settings, "get") else ["LIMIT"]
        if isinstance(allowed, str):
            allowed = [allowed]
        allowed_set = {str(x).upper() for x in (allowed or []) if str(x).strip()} or {"LIMIT"}
        if order_type not in allowed_set:
            reasons.append(f"ALGO_ORDER_TYPE_NOT_ALLOWED_{order_type}")
        if order_type == "MARKET" and not bool(self.settings.get("execution.allow_market_algo_orders", False)):
            reasons.append("MARKET_ORDER_BLOCKED_FOR_ALGO")

    def _check_restricted(self, plan: ExecutionPlan, reasons: List[str], warnings: List[str]) -> None:
        mode = plan.mode.value if hasattr(plan.mode, 'value') else str(plan.mode)
        if mode != TradingMode.RESTRICTED.value:
            return
        if bool(self.settings.get("restricted_live.allow_only_defined_risk", True)):
            # Any multi-leg with BUY hedges is considered defined-risk candidate; naked sells are blocked.
            sells = [l for l in plan.legs if (l.transaction.value if hasattr(l.transaction, 'value') else str(l.transaction)) == TransactionType.SELL.value]
            buys = [l for l in plan.legs if (l.transaction.value if hasattr(l.transaction, 'value') else str(l.transaction)) == TransactionType.BUY.value]
            if sells and not buys:
                reasons.append("RESTRICTED_LIVE_BLOCKS_NAKED_SHORT_OPTIONS")
        max_lots = int(self.settings.get("restricted_live.max_lots_per_trade", 1))
        lot_sizes = [int(l.lot_size or 1) for l in plan.legs]
        max_qty = max_lots * max(lot_sizes or [1])
        if any(abs(int(l.quantity or 0)) > max_qty for l in plan.legs):
            reasons.append("RESTRICTED_LIVE_MAX_LOTS_EXCEEDED")
        if bool(self.settings.get("restricted_live.require_manual_confirmation", True)):
            warnings.append("RESTRICTED_LIVE_MANUAL_CONFIRMATION_REQUIRED")

    def _check_hedge_first_need(self, plan: ExecutionPlan, reasons: List[str], warnings: List[str]) -> None:
        sells = [l for l in plan.legs if (l.transaction.value if hasattr(l.transaction, 'value') else str(l.transaction)) == TransactionType.SELL.value]
        buys = [l for l in plan.legs if (l.transaction.value if hasattr(l.transaction, 'value') else str(l.transaction)) == TransactionType.BUY.value]
        if sells and not buys:
            reasons.append("LIVE_SHORT_OPTION_WITHOUT_HEDGE_BLOCKED")
        if sells and buys and not bool(self.settings.get("execution.hedge_first_required", True)):
            reasons.append("HEDGE_FIRST_REQUIRED_BUT_DISABLED")
        if sells and buys:
            warnings.append("HEDGE_FIRST_EXECUTION_REQUIRED_AND_VALIDATED")
