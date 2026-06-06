from __future__ import annotations

from typing import Any, Dict, Iterable, List

from .models import GateDecision, GateStatus, Severity, first, instrument_of, safe_float, safe_int


class BrokerReconciliationV2:
    """Detects internal/broker mismatches before the system trusts positions."""

    def __init__(self, config: Dict[str, Any] | None = None):
        cfg = config or {}
        self.qty_tolerance = safe_int(cfg.get("qty_tolerance"), 0)
        self.pnl_tolerance = safe_float(cfg.get("pnl_tolerance"), 50.0)
        self.force_sync_enabled = bool(cfg.get("dashboard_force_sync_enabled", True))

    def evaluate(self, internal_positions: Iterable[Dict[str, Any]], broker_rows: Iterable[Dict[str, Any]], executions: Iterable[Dict[str, Any]], symbol: str = "ALL") -> Dict[str, Any]:
        internal = [r for r in internal_positions if self._match_symbol(r, symbol)]
        broker = [r for r in broker_rows if self._match_symbol(r, symbol)]
        execs = [r for r in executions if self._match_symbol(r, symbol)]
        diffs: List[Dict[str, Any]] = []
        by_key_broker = {self._key(r): r for r in broker if self._key(r)}
        for row in internal:
            key = self._key(row)
            b = by_key_broker.get(key)
            if not b:
                diffs.append({"type": "BROKER_POSITION_MISSING", "instrument": instrument_of(row), "internal_qty": self._qty(row), "broker_qty": 0, "action": "FORCE_SYNC_OR_PAUSE"})
                continue
            qdiff = self._qty(row) - self._qty(b)
            pdiff = safe_float(row.get("net_pnl")) - safe_float(b.get("net_pnl"))
            if abs(qdiff) > self.qty_tolerance or abs(pdiff) > self.pnl_tolerance:
                diffs.append({"type": "POSITION_DIFF", "instrument": instrument_of(row), "internal_qty": self._qty(row), "broker_qty": self._qty(b), "pnl_diff": round(pdiff,2), "action": "FORCE_SYNC_BEFORE_NEW_TRADE"})
        orphan = self._orphan_orders(execs, internal, broker)
        diffs.extend(orphan)
        status = GateStatus.BLOCK if diffs else GateStatus.PASS
        check = GateDecision("Broker Reconciliation v2", status, 100.0 if not diffs else 35.0, "Internal and broker state match." if not diffs else f"{len(diffs)} broker/internal mismatch issue(s) detected.", "Allow new trade." if not diffs else "Pause new trades and run forced broker sync.", Severity.CRITICAL if diffs else Severity.INFO, {"diff_count": len(diffs), "force_sync_enabled": self.force_sync_enabled})
        return {"symbol": symbol, "summary": check.to_dict(), "diffs": diffs, "force_sync_available": self.force_sync_enabled}

    def _match_symbol(self, row: Dict[str, Any], symbol: str) -> bool:
        if not symbol or symbol.upper() == "ALL":
            return True
        inst = instrument_of(row)
        return not inst or inst == symbol.upper()

    def _key(self, row: Dict[str, Any]) -> str:
        return str(first(row.get("tradingsymbol"), row.get("trade_id"), row.get("instrument"), row.get("symbol"), default="")).upper()

    def _qty(self, row: Dict[str, Any]) -> int:
        return safe_int(first(row.get("remaining_qty"), row.get("qty"), row.get("quantity"), row.get("net_quantity"), default=0))

    def _orphan_orders(self, executions: List[Dict[str, Any]], internal: List[Dict[str, Any]], broker: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        pos_keys = {self._key(r) for r in internal + broker if self._key(r)}
        out = []
        for e in executions[-150:]:
            status = str(first(e.get("status"), e.get("order_status"), default="")).upper()
            if any(x in status for x in ("OPEN", "PENDING", "PLACED")) and self._key(e) not in pos_keys:
                out.append({"type": "ORPHAN_ORDER", "instrument": instrument_of(e), "order_id": first(e.get("order_id"), e.get("execution_id"), default=""), "status": status, "action": "VERIFY_FILL_OR_CANCEL"})
        return out
