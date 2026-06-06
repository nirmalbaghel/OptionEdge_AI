from __future__ import annotations
from typing import Any, Dict, Optional


def _num(x: Any, default: float = 0.0) -> float:
    try:
        if x in (None, "", "None", "null"):
            return default
        return float(x)
    except Exception:
        return default


def _int(x: Any, default: int = 0) -> int:
    try:
        if x in (None, "", "None", "null"):
            return default
        return int(float(x))
    except Exception:
        return default


class SpreadOrderPlanner:
    """Extracts selected-leg quote/depth from broker/data-truth enriched plan.

    It never invents bid/ask/depth. If runtime metadata is absent, the smart
    execution router can be configured to fail closed or warn-only.
    """

    def leg_quote(self, leg: Any, plan: Any, broker: Any = None) -> Dict[str, Any]:
        meta = {}
        try:
            meta = dict(getattr(plan, "metadata", {}) or {})
        except Exception:
            meta = {}
        key = str(getattr(leg, "tradingsymbol", "") or getattr(leg, "symbol_hint", ""))
        q = {}
        for source_key in ("selected_leg_quotes", "leg_quotes", "quotes", "data_truth_quotes"):
            source = meta.get(source_key)
            if isinstance(source, dict):
                q = source.get(key) or source.get(str(getattr(leg, "symbol_hint", ""))) or {}
                if q:
                    break
        # Common fallback: leg.price is a reference, not a fake bid/ask.
        ref = _num(getattr(leg, "price", None), 0.0)
        return {
            "bid": q.get("bid"),
            "ask": q.get("ask"),
            "bid_qty": _int(q.get("bid_qty") or q.get("buy_quantity") or q.get("depth_buy_qty"), 0),
            "ask_qty": _int(q.get("ask_qty") or q.get("sell_quantity") or q.get("depth_sell_qty"), 0),
            "ltp": q.get("ltp", ref),
            "quote_age_seconds": q.get("quote_age_seconds"),
            "reference_price": ref,
        }
