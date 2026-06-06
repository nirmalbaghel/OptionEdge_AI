from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple


@dataclass(frozen=True)
class MarketDataGateResult:
    timestamp: str
    approved: bool
    status: str
    severity: str
    reasons: List[str] = field(default_factory=list)
    diagnostics: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class PreTradeMarketDataGate:
    """Desk-grade option microstructure gate.

    Blocks not only missing/stale bid/ask but also wide spread, insufficient depth,
    intended-size impact cost, stale leg quote timestamp, quote mismatch between
    sources, low last-traded quantity, and strong adverse orderbook imbalance.
    """

    def __init__(self, settings: Any = None):
        self.settings = settings
        self.require_option_rows = bool(self._get("data_quality.require_option_rows", True))
        self.require_bid_ask = bool(self._get("data_quality.require_bid_ask_for_execution", True))
        self.require_fresh_quote = bool(self._get("data_quality.require_fresh_option_quote_for_execution", True))
        self.max_stale_rows = int(self._get("data_quality.max_stale_option_rows_for_execution", 0))
        self.max_quote_age_seconds = int(self._get("data_quality.max_leg_quote_age_seconds", 7))
        self.max_bid_ask_spread_pct = float(self._get("data_quality.max_bid_ask_spread_pct", 4.0))
        self.max_impact_cost_pct = float(self._get("data_quality.max_impact_cost_pct", 3.0))
        self.min_depth_qty_multiplier = float(self._get("data_quality.min_depth_qty_multiplier", 1.0))
        self.min_last_traded_qty = int(self._get("data_quality.min_last_traded_qty", 1))
        self.max_quote_mismatch_pct = float(self._get("data_quality.max_quote_mismatch_pct", 2.0))
        self.max_adverse_imbalance = float(self._get("data_quality.max_adverse_orderbook_imbalance", 0.75))

    def evaluate(self, chain: Any, strike: Any = None) -> MarketDataGateResult:
        reasons: List[str] = []
        diagnostics: Dict[str, Any] = {"rows": 0, "legs": []}
        rows = list(getattr(chain, "strikes", []) or [])
        diagnostics["rows"] = len(rows)
        if self.require_option_rows and not rows:
            reasons.append("NO_OPTION_CHAIN_ROWS")
        stale_rows = int(getattr(chain, "stale_rows", 0) or 0)
        diagnostics["stale_rows"] = stale_rows
        if self.require_fresh_quote and stale_rows > self.max_stale_rows:
            reasons.append(f"STALE_OPTION_CHAIN_ROWS:{stale_rows}>{self.max_stale_rows}")
        target_legs = list(getattr(strike, "legs", []) or [])
        if self.require_bid_ask and target_legs:
            for leg in target_legs:
                strike_price = float(getattr(leg, "strike", 0) or 0)
                opt_type = str(getattr(getattr(leg, "option_type", None), "value", getattr(leg, "option_type", ""))).upper()
                side = "ce" if opt_type == "CE" else "pe"
                row = self._find_row(rows, strike_price) or {}
                qty = int(getattr(leg, "quantity", 0) or 0)
                diag = self._leg_diag(row, side, qty, getattr(leg, "tradingsymbol", None) or f"{strike_price:g}{opt_type}")
                diagnostics["legs"].append(diag)
                reasons.extend(self._leg_reasons(diag))
        approved = not reasons
        return MarketDataGateResult(datetime.now().isoformat(), approved, "APPROVED" if approved else "BLOCKED", "INFO" if approved else "BLOCK", reasons or ["Desk microstructure data gate approved"], diagnostics)

    def _leg_diag(self, row: Dict[str, Any], side: str, qty: int, label: str) -> Dict[str, Any]:
        bid = self._num(row.get(f"{side}_bid") or row.get(f"{side}_best_bid") or row.get(f"{side}_bid_price"))
        ask = self._num(row.get(f"{side}_ask") or row.get(f"{side}_best_ask") or row.get(f"{side}_ask_price"))
        ltp = self._num(row.get(f"{side}_ltp") or row.get(f"{side}_last_price") or row.get(f"{side}_price"))
        mid = (bid + ask) / 2 if bid > 0 and ask > 0 else ltp
        spread_pct = ((ask - bid) / mid * 100.0) if mid > 0 and ask >= bid else 999.0
        bid_qty = int(self._num(row.get(f"{side}_bid_qty") or row.get(f"{side}_best_bid_qty") or row.get(f"{side}_depth_bid_qty") or row.get("bid_qty")))
        ask_qty = int(self._num(row.get(f"{side}_ask_qty") or row.get(f"{side}_best_ask_qty") or row.get(f"{side}_depth_ask_qty") or row.get("ask_qty")))
        ltq = int(self._num(row.get(f"{side}_ltq") or row.get(f"{side}_last_traded_quantity") or row.get("last_traded_quantity")))
        quote_ts = row.get(f"{side}_quote_timestamp") or row.get("quote_timestamp") or row.get("timestamp")
        age = self._age_seconds(quote_ts)
        broker_ltp = self._num(row.get(f"{side}_broker_ltp") or row.get(f"{side}_kite_ltp") or 0.0)
        ws_ltp = self._num(row.get(f"{side}_ws_ltp") or row.get(f"{side}_websocket_ltp") or 0.0)
        quote_mismatch_pct = abs(broker_ltp - ws_ltp) / max(1.0, (broker_ltp + ws_ltp) / 2) * 100.0 if broker_ltp > 0 and ws_ltp > 0 else 0.0
        depth_needed = max(1, int(qty * self.min_depth_qty_multiplier))
        depth_available = min(x for x in [bid_qty or 10**9, ask_qty or 10**9])
        if depth_available == 10**9:
            depth_available = 0
        impact_pct = max(0.0, qty - depth_available) / max(1, qty) * self.max_bid_ask_spread_pct + spread_pct
        imbalance = (bid_qty - ask_qty) / max(1, bid_qty + ask_qty) if (bid_qty + ask_qty) > 0 else 0.0
        return {"label": label, "bid": bid, "ask": ask, "ltp": ltp, "mid": mid, "spread_pct": round(spread_pct, 4), "bid_qty": bid_qty, "ask_qty": ask_qty, "depth_needed": depth_needed, "depth_available": depth_available, "impact_cost_pct": round(impact_pct, 4), "last_traded_qty": ltq, "quote_age_seconds": age, "quote_mismatch_pct": round(quote_mismatch_pct, 4), "orderbook_imbalance": round(imbalance, 4)}

    def _leg_reasons(self, d: Dict[str, Any]) -> List[str]:
        label = d.get("label")
        out: List[str] = []
        if d["bid"] <= 0 or d["ask"] <= 0 or d["ltp"] <= 0 or d["ask"] < d["bid"]:
            out.append(f"INVALID_OR_MISSING_BID_ASK:{label}:bid={d['bid']},ask={d['ask']},ltp={d['ltp']}")
        if d["spread_pct"] > self.max_bid_ask_spread_pct:
            out.append(f"WIDE_BID_ASK_SPREAD:{label}:{d['spread_pct']}%>{self.max_bid_ask_spread_pct}%")
        if d["depth_needed"] > 0 and d["depth_available"] < d["depth_needed"]:
            out.append(f"INSUFFICIENT_ORDERBOOK_DEPTH:{label}:{d['depth_available']}<{d['depth_needed']}")
        if d["impact_cost_pct"] > self.max_impact_cost_pct:
            out.append(f"IMPACT_COST_TOO_HIGH:{label}:{d['impact_cost_pct']}%>{self.max_impact_cost_pct}%")
        if d["last_traded_qty"] and d["last_traded_qty"] < self.min_last_traded_qty:
            out.append(f"LOW_LAST_TRADED_QTY:{label}:{d['last_traded_qty']}<{self.min_last_traded_qty}")
        if d["quote_age_seconds"] is not None and d["quote_age_seconds"] > self.max_quote_age_seconds:
            out.append(f"STALE_LEG_QUOTE:{label}:{d['quote_age_seconds']}s>{self.max_quote_age_seconds}s")
        if d["quote_mismatch_pct"] > self.max_quote_mismatch_pct:
            out.append(f"BROKER_WS_QUOTE_MISMATCH:{label}:{d['quote_mismatch_pct']}%>{self.max_quote_mismatch_pct}%")
        if abs(d["orderbook_imbalance"]) > self.max_adverse_imbalance:
            out.append(f"ADVERSE_ORDERBOOK_IMBALANCE:{label}:{d['orderbook_imbalance']}")
        return out

    @staticmethod
    def _find_row(rows: List[Dict[str, Any]], strike: float) -> Dict[str, Any] | None:
        for row in rows:
            try:
                if abs(float(row.get("strike") or row.get("strike_price") or 0) - float(strike)) < 1e-9:
                    return row
            except Exception:
                continue
        return None

    @staticmethod
    def _age_seconds(v: Any) -> int | None:
        if not v:
            return None
        try:
            if isinstance(v, datetime):
                dt = v
            else:
                dt = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return int(max(0, (datetime.now(timezone.utc) - dt.astimezone(timezone.utc)).total_seconds()))
        except Exception:
            return None

    @staticmethod
    def _num(v: Any) -> float:
        try:
            return float(v or 0)
        except Exception:
            return 0.0

    def _get(self, key: str, default: Any = None) -> Any:
        return getattr(self.settings, "get", lambda k, d=None: d)(key, default)
