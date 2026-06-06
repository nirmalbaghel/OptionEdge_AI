from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import date, datetime
from typing import Any, Dict, List, Tuple


@dataclass(frozen=True)
class ReconciliationGateResult:
    timestamp: str
    approved: bool
    status: str
    severity: str
    mismatches: List[str] = field(default_factory=list)
    expected_symbols: List[str] = field(default_factory=list)
    broker_symbols: List[str] = field(default_factory=list)
    open_orders: List[Dict[str, Any]] = field(default_factory=list)
    diagnostics: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class InstitutionalReconciliationGate:
    """Quantity-level broker truth reconciliation.

    Compares internal state against broker state by symbol, signed quantity,
    exchange, product, lot count, side, average price tolerance, open order state,
    partial fills, rejected orders, and broker-vs-internal P&L when available.
    Any unreadable broker state is fail-closed for LIVE/RESTRICTED use.
    """

    def __init__(self, broker: Any, settings: Any = None):
        self.broker = broker
        self.settings = settings
        self.block_on_unreadable = bool(self._get("broker_reconciliation.block_on_unreadable", True))
        self.block_on_open_orders = bool(self._get("broker_reconciliation.block_on_open_orders", True))
        self.price_tolerance_pct = float(self._get("broker_reconciliation.avg_price_tolerance_pct", 1.0))
        self.pnl_tolerance = float(self._get("broker_reconciliation.pnl_tolerance_abs", 25.0))
        self.reconcile_paper_positions = bool(self._get("broker_reconciliation.reconcile_paper_positions_against_broker", False))
        self.ignore_expired_paper_positions = bool(self._get("broker_reconciliation.ignore_expired_paper_positions_in_broker_gate", True))

    def evaluate(self, managed_positions: List[Any]) -> ReconciliationGateResult:
        expected_legs = self._expected_legs(managed_positions)
        positions_status, broker_positions = self._positions()
        orders_status, broker_orders = self._orders()
        mismatches: List[str] = []
        broker_last_error = getattr(self.broker, "last_positions_error", None) or getattr(self.broker, "last_orders_error", None)
        if broker_last_error:
            mismatches.append(f"BROKER_LAST_ERROR:{broker_last_error}")
        if positions_status != "OK":
            mismatches.append("BROKER_POSITIONS_UNREADABLE")
        if orders_status != "OK":
            mismatches.append("BROKER_ORDERS_UNREADABLE")
        broker_map = self._broker_position_map(broker_positions)
        expected_symbols = sorted(expected_legs.keys())
        broker_symbols = sorted(k for k, v in broker_map.items() if int(v.get("quantity", 0)) != 0)
        for sym, exp in expected_legs.items():
            br = broker_map.get(sym)
            if not br:
                mismatches.append(f"EXPECTED_POSITION_MISSING_AT_BROKER:{sym}")
                continue
            if int(br.get("quantity", 0)) != int(exp.get("quantity", 0)):
                mismatches.append(f"QUANTITY_MISMATCH:{sym}:internal={exp.get('quantity')}:broker={br.get('quantity')}")
            if str(exp.get("exchange") or "").upper() and str(br.get("exchange") or "").upper() and str(exp.get("exchange")).upper() != str(br.get("exchange")).upper():
                mismatches.append(f"EXCHANGE_MISMATCH:{sym}:internal={exp.get('exchange')}:broker={br.get('exchange')}")
            if str(exp.get("product") or "").upper() and str(br.get("product") or "").upper() and str(exp.get("product")).upper() != str(br.get("product")).upper():
                mismatches.append(f"PRODUCT_MISMATCH:{sym}:internal={exp.get('product')}:broker={br.get('product')}")
            exp_avg = float(exp.get("average_price") or 0); br_avg = float(br.get("average_price") or 0)
            if exp_avg > 0 and br_avg > 0:
                pct = abs(exp_avg - br_avg) / max(1.0, br_avg) * 100.0
                if pct > self.price_tolerance_pct:
                    mismatches.append(f"AVG_PRICE_MISMATCH:{sym}:{pct:.2f}%>{self.price_tolerance_pct}%")
            exp_pnl = exp.get("pnl")
            br_pnl = br.get("pnl")
            if exp_pnl is not None and br_pnl is not None and abs(float(exp_pnl) - float(br_pnl)) > self.pnl_tolerance:
                mismatches.append(f"PNL_MISMATCH:{sym}:internal={exp_pnl}:broker={br_pnl}")
        for sym in [x for x in broker_symbols if x not in expected_legs]:
            mismatches.append(f"UNEXPECTED_BROKER_POSITION:{sym}:qty={broker_map[sym].get('quantity')}")
        open_orders = [o for o in broker_orders if str(o.get("status") or "").upper() in {"OPEN", "TRIGGER PENDING", "VALIDATION PENDING", "PUT ORDER REQ RECEIVED", "AMO REQ RECEIVED", "MODIFY VALIDATION PENDING"}]
        partial_orders = [o for o in broker_orders if str(o.get("status") or "").upper() in {"PARTIAL", "PARTIALLY FILLED"} or int(float(o.get("pending_quantity") or 0)) > 0]
        rejected_orders = [o for o in broker_orders if str(o.get("status") or "").upper() in {"REJECTED", "CANCELLED"} and str(o.get("tag") or "").startswith("OEAI")]
        if open_orders and self.block_on_open_orders:
            mismatches.append(f"BROKER_OPEN_ORDERS_PRESENT:{len(open_orders)}")
        if partial_orders:
            mismatches.append(f"BROKER_PARTIAL_ORDERS_PRESENT:{len(partial_orders)}")
        if rejected_orders:
            mismatches.append(f"BROKER_REJECTED_OEAI_ORDERS_PRESENT:{len(rejected_orders)}")
        unreadable_block = self.block_on_unreadable and (positions_status != "OK" or orders_status != "OK" or broker_last_error)
        approved = not mismatches and not unreadable_block
        diagnostics = {"positions_status": positions_status, "orders_status": orders_status, "broker_positions_count": len(broker_positions), "broker_orders_count": len(broker_orders), "expected_detail": expected_legs, "broker_detail": broker_map, "partial_orders": partial_orders[:20], "rejected_orders": rejected_orders[:20], "paper_reconciliation_enabled": self.reconcile_paper_positions, "ignore_expired_paper_positions": self.ignore_expired_paper_positions}
        return ReconciliationGateResult(datetime.now().isoformat(), approved, "SYNCED" if approved else "DESYNC_BLOCK", "INFO" if approved else "FATAL", mismatches, expected_symbols, broker_symbols, open_orders[:20], diagnostics)

    def _expected_legs(self, managed_positions: List[Any]) -> Dict[str, Dict[str, Any]]:
        out: Dict[str, Dict[str, Any]] = {}
        today = date.today()
        for p in managed_positions or []:
            mode = str(getattr(p, "mode", "") or "").upper()
            # PAPER/SHADOW/RESEARCH positions are local/simulated exposure. They
            # must not be treated as broker-missing LIVE exposure unless config
            # explicitly asks for broker comparison. This keeps one stale paper
            # record from pausing live scans forever.
            if mode in {"PAPER", "SHADOW", "RESEARCH", "BACKTEST", "REPLAY"} and not self.reconcile_paper_positions:
                continue
            if mode in {"PAPER", "SHADOW", "RESEARCH", "BACKTEST", "REPLAY"} and self.ignore_expired_paper_positions and self._position_expired(p, today):
                continue
            product = getattr(p, "product", None) or getattr(p, "order_product", None) or "MIS"
            pnl = getattr(p, "unrealized_pnl", None)
            for leg in getattr(p, "legs", []) or []:
                sym = str(getattr(leg, "tradingsymbol", None) or getattr(leg, "symbol", None) or "")
                if not sym:
                    continue
                qty = int(getattr(leg, "open_quantity", None) if getattr(leg, "open_quantity", None) is not None else getattr(leg, "quantity", 0) or 0)
                if qty == 0:
                    continue
                tx = str(getattr(getattr(leg, "transaction", None), "value", getattr(leg, "transaction", ""))).upper()
                signed = qty if tx == "BUY" else -qty if tx == "SELL" else qty
                row = out.setdefault(sym, {"quantity": 0, "exchange": getattr(leg, "exchange", "NFO"), "product": product, "average_price": getattr(leg, "price", None), "pnl": pnl, "mode": mode})
                row["quantity"] += signed
        return out

    @staticmethod
    def _position_expired(p: Any, today: date) -> bool:
        expiries = []
        for leg in getattr(p, "legs", []) or []:
            raw = getattr(leg, "expiry", None)
            if not raw:
                continue
            try:
                expiries.append(date.fromisoformat(str(raw)[:10]))
            except Exception:
                pass
        return bool(expiries) and max(expiries) < today

    def _broker_position_map(self, positions: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
        out: Dict[str, Dict[str, Any]] = {}
        for p in positions or []:
            sym = str(p.get("tradingsymbol") or p.get("symbol") or "")
            if not sym:
                continue
            out[sym] = {"quantity": self._position_qty(p), "exchange": p.get("exchange"), "product": p.get("product"), "average_price": float(p.get("average_price") or p.get("buy_price") or p.get("sell_price") or 0), "pnl": p.get("pnl") if p.get("pnl") is not None else p.get("unrealised")}
        return out

    def _positions(self) -> Tuple[str, List[Dict[str, Any]]]:
        if not self.broker or not hasattr(self.broker, "positions"):
            return "UNAVAILABLE", []
        try:
            raw = self.broker.positions()
            if raw is None:
                return "ERROR", []
            if isinstance(raw, dict):
                raw = raw.get("net", []) or raw.get("day", []) or []
            return "OK", list(raw or [])
        except Exception as exc:
            if self.broker is not None:
                try: setattr(self.broker, "last_positions_error", repr(exc))
                except Exception: pass
            return "ERROR", []

    def _orders(self) -> Tuple[str, List[Dict[str, Any]]]:
        if not self.broker or not hasattr(self.broker, "orders"):
            return "UNAVAILABLE", []
        try:
            raw = self.broker.orders()
            if raw is None:
                return "ERROR", []
            return "OK", list(raw or [])
        except Exception as exc:
            if self.broker is not None:
                try: setattr(self.broker, "last_orders_error", repr(exc))
                except Exception: pass
            return "ERROR", []

    @staticmethod
    def _position_qty(p: Dict[str, Any]) -> int:
        try:
            return int(float(p.get("quantity") or p.get("net_quantity") or p.get("day_quantity") or 0))
        except Exception:
            return 0

    def _get(self, key: str, default: Any = None) -> Any:
        return getattr(self.settings, "get", lambda k, d=None: d)(key, default)
