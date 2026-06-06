from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional

from .models import first, instrument_of, safe_float, safe_int, GateStatus


_ORDER_STAGES = {
    "CREATED": 5,
    "SUBMITTED": 15,
    "OPEN": 25,
    "PARTIAL": 45,
    "FILLED": 65,
    "PROTECTION_PENDING": 72,
    "PROTECTED": 85,
    "EXIT_PENDING": 90,
    "CLOSED": 100,
    "REJECTED": -50,
    "FAILED": -80,
    "CANCELLED": -20,
    "UNKNOWN": 0,
}


@dataclass(frozen=True)
class OrderLifecycleRow:
    order_id: str
    trade_id: str
    instrument: str
    strategy: str
    order_state: str
    expected_qty: int
    filled_qty: int
    remaining_qty: int
    fill_verified: str
    protection_status: str
    sl_verified: str
    target_verified: str
    next_action: str
    risk_status: str
    last_update: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class OrderLifecycleStateMachine:
    """Normalizes broker/execution events into a strict order lifecycle state.

    It does not place orders directly. It creates a production-safe command view
    that the execution layer can consume before permitting new trades.
    """

    def __init__(self, config: Dict[str, Any] | None = None):
        cfg = config or {}
        self.fill_tolerance_qty = safe_int(cfg.get("fill_tolerance_qty"), 0)
        self.require_sl_target_for_live = bool(cfg.get("require_sl_target_for_live", True))
        self.require_mandatory_sl = bool(cfg.get("require_mandatory_sl", True))
        self.require_target_with_sl = bool(cfg.get("require_target_with_sl", False))
        self.reject_unknown_live_state = bool(cfg.get("reject_unknown_live_state", True))

    def evaluate(self, executions: Iterable[Dict[str, Any]], orders: Iterable[Dict[str, Any]], positions: Iterable[Dict[str, Any]], symbol: str = "ALL") -> Dict[str, Any]:
        rows = self._combine(executions, orders, positions, symbol)
        lifecycle = [self._classify(row).to_dict() for row in rows]
        blockers = [r for r in lifecycle if r["risk_status"] == "BLOCK"]
        warnings = [r for r in lifecycle if r["risk_status"] == "WARN"]
        status = "BLOCK" if blockers else "WARN" if warnings else "PASS"
        return {
            "summary": {
                "status": status,
                "orders_tracked": len(lifecycle),
                "blocked_orders": len(blockers),
                "warning_orders": len(warnings),
                "new_trade_permission": "BLOCK_NEW_TRADE" if blockers else "ALLOW_WITH_CAUTION" if warnings else "ALLOW",
                "reason": "Order lifecycle is clean." if status == "PASS" else "One or more orders need broker/execution verification.",
            },
            "orders": lifecycle or [{
                "status": "NO_ORDER_EVENTS",
                "next_action": "No live order lifecycle events found for the selected symbol.",
            }],
        }

    def _combine(self, executions, orders, positions, symbol: str) -> List[Dict[str, Any]]:
        collected: Dict[str, Dict[str, Any]] = {}
        for src, rows in (("execution", executions), ("order", orders), ("position", positions)):
            for row in rows or []:
                if not isinstance(row, dict) or not self._match_symbol(row, symbol):
                    continue
                key = str(first(row.get("order_id"), row.get("broker_order_id"), row.get("trade_id"), row.get("position_id"), default=""))
                if not key:
                    continue
                current = collected.setdefault(key, {"_sources": set()})
                current.update(row)
                current["_sources"].add(src)
        out = []
        for row in collected.values():
            row["sources"] = ",".join(sorted(row.pop("_sources", set())))
            out.append(row)
        return sorted(out, key=lambda r: str(first(r.get("timestamp"), r.get("updated_at"), r.get("entry_time"), default="")))

    def _classify(self, row: Dict[str, Any]) -> OrderLifecycleRow:
        state = self._state(row)
        expected = abs(safe_int(first(row.get("qty"), row.get("quantity"), row.get("expected_qty"), row.get("order_qty"), default=0)))
        filled = abs(safe_int(first(row.get("filled_qty"), row.get("filled_quantity"), row.get("executed_quantity"), default=0)))
        # For position rows, remaining_qty usually means still-open position quantity,
        # not unfilled order quantity. Treat an open position as filled for lifecycle
        # verification, otherwise the dashboard shows false fill_verified=NO.
        sources = str(row.get("sources", ""))
        if filled == 0 and "position" in sources and expected > 0 and state in {"OPEN", "FILLED", "PARTIAL", "PROTECTION_PENDING"}:
            filled = expected
        remaining = max(0, expected - filled) if expected else abs(safe_int(first(row.get("pending_qty"), row.get("remaining_quantity"), default=0)))
        filled_ok = expected == 0 or abs(expected - filled) <= self.fill_tolerance_qty or state in {"CLOSED"}
        sl = self._verified(row, ("sl_order_id", "stop_loss_order_id", "sl_status", "stop_loss_status"))
        target = self._verified(row, ("target_order_id", "target_status", "tp_order_id", "profit_order_id"))
        if state in {"CLOSED", "REJECTED", "CANCELLED"}:
            protection = "VERIFIED"
        elif self.require_target_with_sl:
            protection = "VERIFIED" if (sl and target) else "MISSING"
        elif self.require_mandatory_sl:
            protection = "VERIFIED" if sl else "MISSING"
        else:
            protection = "VERIFIED" if (sl or target) else "MISSING"
        risk_status = self._risk_status(state, expected, filled, protection)
        next_action = self._next_action(state, expected, filled, remaining, protection)
        return OrderLifecycleRow(
            order_id=str(first(row.get("order_id"), row.get("broker_order_id"), default="")),
            trade_id=str(first(row.get("trade_id"), row.get("position_id"), default="")),
            instrument=instrument_of(row),
            strategy=str(first(row.get("strategy"), row.get("selected_strategy"), default="")),
            order_state=state,
            expected_qty=expected,
            filled_qty=filled,
            remaining_qty=remaining,
            fill_verified="YES" if filled_ok else "NO",
            protection_status=protection,
            sl_verified="YES" if sl else "NO",
            target_verified="YES" if target else "NO",
            next_action=next_action,
            risk_status=risk_status,
            last_update=str(first(row.get("timestamp"), row.get("updated_at"), row.get("entry_time"), default="")),
        )

    def _state(self, row: Dict[str, Any]) -> str:
        raw = str(first(row.get("order_state"), row.get("order_status"), row.get("status"), row.get("execution_status"), default="UNKNOWN")).upper()
        if any(x in raw for x in ("REJECT", "FAILED", "ERROR")):
            return "REJECTED"
        if "CANCEL" in raw:
            return "CANCELLED"
        if any(x in raw for x in ("COMPLETE", "FILLED", "EXECUTED")):
            return "FILLED"
        if "PARTIAL" in raw:
            return "PARTIAL"
        if any(x in raw for x in ("OPEN", "PENDING", "TRIGGER")):
            return "OPEN"
        if any(x in raw for x in ("CLOSED", "EXIT")):
            return "CLOSED"
        return raw if raw in _ORDER_STAGES else "UNKNOWN"

    def _verified(self, row: Dict[str, Any], keys: Iterable[str]) -> bool:
        text = " ".join(str(row.get(k, "")) for k in keys).upper()
        if any(x in text for x in ("YES", "TRUE", "PLACED", "OPEN", "TRIGGER", "COMPLETE", "VERIFIED")):
            return True
        return any(row.get(k) not in (None, "", "None", "null", 0) for k in keys)

    def _risk_status(self, state: str, expected: int, filled: int, protection: str) -> str:
        if state in {"REJECTED", "FAILED", "UNKNOWN"} and self.reject_unknown_live_state:
            return "BLOCK"
        if expected and 0 < filled < expected:
            return "WARN"
        # Any active filled/open position without verified SL/target protection is unsafe.
        # This covers PAPER_OPEN/OPEN rows as well as broker FILLED rows.
        if state in {"OPEN", "FILLED", "PARTIAL", "PROTECTION_PENDING"} and self.require_sl_target_for_live and filled > 0 and protection != "VERIFIED":
            return "BLOCK"
        return "PASS"

    def _next_action(self, state: str, expected: int, filled: int, remaining: int, protection: str) -> str:
        if state in {"REJECTED", "FAILED"}:
            return "Do not retry automatically. Read broker rejection reason and require manual review."
        if state == "UNKNOWN":
            return "Force broker sync before any new trade."
        if expected and 0 < filled < expected:
            return f"Partial fill detected: {filled}/{expected}. Reconcile remaining quantity {remaining}."
        if state in {"OPEN", "FILLED", "PARTIAL", "PROTECTION_PENDING"} and filled > 0 and protection != "VERIFIED":
            return "Active position/order has no mandatory verified stop-loss protection. Block new trades and place/verify SL immediately."
        return "Lifecycle state is acceptable."

    def _match_symbol(self, row: Dict[str, Any], symbol: str) -> bool:
        if not symbol or symbol.upper() == "ALL":
            return True
        inst = instrument_of(row)
        return not inst or inst == symbol.upper()
