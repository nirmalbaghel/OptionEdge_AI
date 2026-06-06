from __future__ import annotations
from collections import defaultdict
from typing import Any, Dict, Iterable, Tuple

def _f(v: Any, default: float = 0.0) -> float:
    try:
        if v in (None, "", "None", "null"):
            return default
        return float(v)
    except Exception:
        return default

def _i(v: Any, default: int = 0) -> int:
    try:
        if v in (None, "", "None", "null"):
            return default
        return int(round(float(v)))
    except Exception:
        return default

def _first(row: Dict[str, Any], *keys: str, default: Any = "") -> Any:
    for key in keys:
        val = row.get(key)
        if val not in (None, "", "None", "null"):
            return val
    return default

def normalize_symbol(value: Any) -> str:
    raw = str(value or "").upper().strip()
    if ":" in raw:
        raw = raw.split(":", 1)[1]
    return raw

def signed_quantity(row: Dict[str, Any]) -> int:
    qty = _i(_first(row, "quantity", "qty", "open_quantity", "remaining_qty", "net_quantity", default=0))
    side = str(_first(row, "side", "transaction_type", "action", default="")).upper()
    if side in {"SELL", "SHORT"} and qty > 0:
        return -qty
    return qty

class BrokerPositionReconciler:
    """Quantity-level internal-vs-broker position truth normalizer.

    It aggregates by (exchange, product, tradingsymbol) so multi-leg option
    spreads are reconciled leg-by-leg instead of by a broad underlying name.
    """
    def _key(self, row: Dict[str, Any]) -> Tuple[str, str, str]:
        return (
            str(_first(row, "exchange", default="NFO")).upper(),
            str(_first(row, "product", default="MIS")).upper(),
            normalize_symbol(_first(row, "tradingsymbol", "symbol", "instrument", "symbol_hint", default="")),
        )

    def aggregate(self, rows: Iterable[Dict[str, Any]]) -> Dict[Tuple[str, str, str], Dict[str, Any]]:
        agg: Dict[Tuple[str, str, str], Dict[str, Any]] = defaultdict(lambda: {"quantity": 0, "avg_price_notional": 0.0, "pnl": 0.0, "rows": 0})
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            key = self._key(row)
            if not key[2]:
                continue
            qty = signed_quantity(row)
            avg = _f(_first(row, "average_price", "avg_price", "entry_price", "avg_entry", default=0.0))
            pnl = _f(_first(row, "pnl", "net_pnl", "unrealized_pnl", "realized_pnl", default=0.0))
            agg[key]["quantity"] += qty
            agg[key]["avg_price_notional"] += abs(qty) * avg
            agg[key]["pnl"] += pnl
            agg[key]["rows"] += 1
        for item in agg.values():
            q = abs(item["quantity"])
            item["average_price"] = round(item["avg_price_notional"] / q, 4) if q else 0.0
            item.pop("avg_price_notional", None)
            item["pnl"] = round(item["pnl"], 2)
        return dict(agg)
