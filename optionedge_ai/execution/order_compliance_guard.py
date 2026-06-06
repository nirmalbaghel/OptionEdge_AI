from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, Iterable, List

from optionedge_ai.contracts.models import ExecutionPlan, SCHEMA_VERSION
from optionedge_ai.execution.order_plan_builder import BrokerOrderRequest


class OrderComplianceError(RuntimeError):
    pass


@dataclass(frozen=True)
class OrderComplianceDecision:
    schema_version: str
    timestamp: str
    decision_id: str
    approved: bool
    status: str
    reasons: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)


class LiveOrderComplianceGuard:
    """Final broker-call compliance guard for retail API algo execution."""

    def __init__(self, settings: Any = None):
        self.settings = settings
        self._lock = threading.Lock()
        self._order_timestamps: List[float] = []

    def assert_plan_allowed(self, plan: ExecutionPlan, orders: Iterable[BrokerOrderRequest]) -> OrderComplianceDecision:
        decision = self.evaluate_plan(plan, list(orders))
        if not decision.approved:
            raise OrderComplianceError("; ".join(decision.reasons) or "ORDER_COMPLIANCE_BLOCKED")
        return decision

    def reserve_order(self, plan: ExecutionPlan, order: BrokerOrderRequest) -> OrderComplianceDecision:
        decision = self.evaluate_plan(plan, [order])
        if not decision.approved:
            raise OrderComplianceError("; ".join(decision.reasons) or "ORDER_COMPLIANCE_BLOCKED")
        if not self._get_bool("execution.algo_order_rate_guard_enabled", True):
            return decision
        max_ops = self._get_float("execution.max_algo_orders_per_second", 9.0)
        if max_ops <= 0:
            return decision
        now = time.monotonic()
        with self._lock:
            self._order_timestamps = [ts for ts in self._order_timestamps if now - ts < 1.0]
            if len(self._order_timestamps) + 1 > max_ops:
                raise OrderComplianceError(
                    f"ALGO_ORDER_RATE_LIMIT_EXCEEDED: pending_second_orders={len(self._order_timestamps)} max_ops={max_ops:.0f}"
                )
            self._order_timestamps.append(now)
        return decision

    def evaluate_plan(self, plan: ExecutionPlan, orders: List[BrokerOrderRequest]) -> OrderComplianceDecision:
        reasons: List[str] = []
        warnings: List[str] = []
        allowed_types = self._allowed_order_types()
        require_tag = self._get_bool("execution.require_algo_order_tag", True)
        allow_ioc = self._get_bool("execution.allow_ioc_algo_orders", False)

        if not getattr(plan, "decision_id", ""):
            reasons.append("ALGO_DECISION_ID_MISSING")
        if not orders:
            reasons.append("ALGO_ORDER_PREVIEW_EMPTY")

        for idx, order in enumerate(orders, 1):
            prefix = f"ORDER_{idx}"
            order_type = str(getattr(order, "order_type", "") or "").upper()
            validity = str(getattr(order, "validity", "") or "").upper()
            tag = str(getattr(order, "tag", "") or "")
            if order_type not in allowed_types:
                reasons.append(f"{prefix}_ORDER_TYPE_NOT_ALLOWED_{order_type or 'MISSING'}")
            if order_type == "MARKET" and not self._get_bool("execution.allow_market_algo_orders", False):
                reasons.append(f"{prefix}_MARKET_ORDER_BLOCKED_FOR_ALGO")
            if order_type == "LIMIT":
                try:
                    price = float(getattr(order, "price", 0.0) or 0.0)
                except Exception:
                    price = 0.0
                if price <= 0:
                    reasons.append(f"{prefix}_LIMIT_PRICE_MISSING")
            if validity == "IOC" and not allow_ioc:
                reasons.append(f"{prefix}_IOC_ORDER_BLOCKED_FOR_ALGO")
            if require_tag and not tag.startswith("OEAI-"):
                reasons.append(f"{prefix}_ALGO_AUDIT_TAG_MISSING")
            if int(getattr(order, "quantity", 0) or 0) <= 0:
                reasons.append(f"{prefix}_QUANTITY_INVALID")
            if not str(getattr(order, "tradingsymbol", "") or ""):
                reasons.append(f"{prefix}_TRADINGSYMBOL_MISSING")

        metadata = {
            "order_count": len(orders),
            "allowed_order_types": sorted(allowed_types),
            "max_algo_orders_per_second": self._get_float("execution.max_algo_orders_per_second", 9.0),
            "rate_guard_enabled": self._get_bool("execution.algo_order_rate_guard_enabled", True),
            "requires_static_ip_operationally": True,
            "audit_tag_required": require_tag,
            "warnings": warnings,
        }
        approved = not reasons
        return OrderComplianceDecision(
            schema_version=SCHEMA_VERSION,
            timestamp=datetime.now().isoformat(timespec="seconds"),
            decision_id=str(getattr(plan, "decision_id", "") or ""),
            approved=approved,
            status="APPROVED" if approved else "BLOCKED",
            reasons=reasons,
            metadata=metadata,
        )

    def _allowed_order_types(self) -> set[str]:
        raw = self._get("execution.allowed_algo_order_types", ["LIMIT"])
        if isinstance(raw, str):
            raw = [raw]
        out = {str(x).strip().upper() for x in (raw or []) if str(x).strip()}
        return out or {"LIMIT"}

    def _get(self, key: str, default: Any = None) -> Any:
        if self.settings is None or not hasattr(self.settings, "get"):
            return default
        try:
            return self.settings.get(key, default)
        except Exception:
            return default

    def _get_bool(self, key: str, default: bool) -> bool:
        return bool(self._get(key, default))

    def _get_float(self, key: str, default: float) -> float:
        try:
            return float(self._get(key, default) or default)
        except Exception:
            return float(default)
