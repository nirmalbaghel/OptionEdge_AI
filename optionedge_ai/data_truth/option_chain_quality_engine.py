from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

from optionedge_ai.data_truth.models import DataTruthCheck, LegTruthSnapshot
from optionedge_ai.data_truth.quote_freshness_validator import QuoteFreshnessValidator


class OptionChainQualityEngine:
    """Validates selected option legs against the option-chain single source rows.

    It is intentionally leg-specific. A chain can look healthy overall while the
    selected leg is stale, illiquid, missing depth or unresolved. This engine
    blocks that exact production risk.
    """

    def __init__(self, settings: Any = None):
        self.settings = settings
        self.max_quote_age_seconds = float(self._get("data_truth.max_quote_age_seconds", self._get("data_quality.max_leg_quote_age_seconds", 7)))
        self.max_spread_pct = float(self._get("data_truth.max_bid_ask_spread_pct", self._get("data_quality.max_bid_ask_spread_pct", 4.0)))
        self.min_depth_multiplier = float(self._get("data_truth.min_depth_qty_multiplier", self._get("data_quality.min_depth_qty_multiplier", 1.0)))
        self.min_chain_rows = int(self._get("data_truth.min_option_chain_rows", self._get("option_chain.min_rows", 8)))
        self.require_selected_leg_row = bool(self._get("data_truth.require_selected_leg_row", True))
        self.require_depth = bool(self._get("data_truth.require_depth", True))
        self.require_instrument_token = bool(self._get("data_truth.require_instrument_token", True))
        self.require_lot_size = bool(self._get("data_truth.require_lot_size", True))
        self.freshness = QuoteFreshnessValidator(self.max_quote_age_seconds)

    def evaluate(self, chain: Any, plan_or_strike: Any = None) -> tuple[DataTruthCheck, List[LegTruthSnapshot]]:
        rows = list(getattr(chain, "strikes", []) or [])
        legs = list(getattr(plan_or_strike, "legs", []) or [])
        reasons: List[str] = []
        warnings: List[str] = []
        if len(rows) < self.min_chain_rows:
            reasons.append(f"INSUFFICIENT_OPTION_CHAIN_ROWS:{len(rows)}<{self.min_chain_rows}")
        stale_rows = int(getattr(chain, "stale_rows", 0) or 0)
        if stale_rows > 0:
            reasons.append(f"STALE_OPTION_CHAIN_ROWS:{stale_rows}")
        leg_snapshots: List[LegTruthSnapshot] = []
        if legs:
            for leg in legs:
                snap = self._leg_snapshot(rows, leg)
                leg_snapshots.append(snap)
                reasons.extend(snap.reasons)
        elif self.require_selected_leg_row:
            warnings.append("SELECTED_LEGS_PENDING_OR_UNAVAILABLE")
        approved = not reasons
        min_leg_score = min([l.quality_score for l in leg_snapshots], default=100.0)
        row_score = min(100.0, len(rows) / max(1, self.min_chain_rows) * 100.0)
        score = max(0.0, min(row_score, min_leg_score) - stale_rows * 5)
        check = DataTruthCheck(
            name="option_chain_quality_engine",
            approved=approved,
            status="PASS" if approved else "BLOCK",
            severity="INFO" if approved else "BLOCK",
            score=round(score, 2),
            reason="Option chain selected-leg quality approved" if approved else "; ".join(reasons[:5]),
            diagnostics={"rows": len(rows), "stale_rows": stale_rows, "warnings": warnings, "reasons": reasons},
        )
        return check, leg_snapshots

    def _leg_snapshot(self, rows: List[Dict[str, Any]], leg: Any) -> LegTruthSnapshot:
        strike = float(getattr(leg, "strike", 0) or 0)
        option_type = str(getattr(getattr(leg, "option_type", None), "value", getattr(leg, "option_type", ""))).upper()
        side = "ce" if option_type == "CE" else "pe"
        row = self._find_row(rows, strike)
        label = getattr(leg, "tradingsymbol", None) or f"{getattr(leg, 'instrument', '')}-{strike:g}-{option_type}"
        reasons: List[str] = []
        if row is None:
            if self.require_selected_leg_row:
                reasons.append(f"SELECTED_LEG_NOT_FOUND_IN_OPTION_CHAIN:{label}")
            row = {}
        ltp = self._num(row.get(f"{side}_ltp") or row.get(f"{side}_last_price") or row.get(f"{side}_price") or getattr(leg, "price", 0))
        bid = self._num(row.get(f"{side}_bid") or row.get(f"{side}_best_bid") or row.get(f"{side}_bid_price"))
        ask = self._num(row.get(f"{side}_ask") or row.get(f"{side}_best_ask") or row.get(f"{side}_ask_price"))
        mid = (bid + ask) / 2 if bid > 0 and ask > 0 else ltp
        bid_qty = int(self._num(row.get(f"{side}_bid_qty") or row.get(f"{side}_best_bid_qty") or row.get(f"{side}_depth_bid_qty") or row.get("bid_qty")))
        ask_qty = int(self._num(row.get(f"{side}_ask_qty") or row.get(f"{side}_best_ask_qty") or row.get(f"{side}_depth_ask_qty") or row.get("ask_qty")))
        depth_available = min([q for q in (bid_qty, ask_qty) if q > 0], default=0)
        qty = int(getattr(leg, "quantity", 0) or 0)
        depth_needed = max(1, int(qty * self.min_depth_multiplier))
        # Use quote/depth snapshot freshness, not last trade recency.  An option
        # may not have traded recently but its broker bid/ask quote can still be
        # fresh and executable.
        quote_ts = row.get(f"{side}_quote_timestamp") or row.get(f"{side}_exchange_timestamp") or row.get(f"{side}_quote_received_at") or row.get("quote_timestamp") or row.get("quote_received_at")
        fresh = self.freshness.evaluate(quote_ts, label=label)
        instrument_token = getattr(leg, "instrument_token", None) or row.get(f"{side}_instrument_token") or row.get("instrument_token")
        lot_size = getattr(leg, "lot_size", None) or row.get(f"{side}_lot_size") or row.get("lot_size")
        try:
            instrument_token = int(float(instrument_token)) if instrument_token not in (None, "", 0, "0") else None
        except Exception:
            instrument_token = None
        try:
            lot_size = int(float(lot_size)) if lot_size not in (None, "", 0, "0") else None
        except Exception:
            lot_size = None
        spread_pct = ((ask - bid) / mid * 100.0) if mid > 0 and ask >= bid > 0 else 999.0
        if ltp <= 0:
            reasons.append(f"MISSING_LTP:{label}")
        if bid <= 0 or ask <= 0 or ask < bid:
            reasons.append(f"MISSING_OR_INVALID_BID_ASK:{label}:bid={bid},ask={ask}")
        if spread_pct > self.max_spread_pct:
            reasons.append(f"BID_ASK_SPREAD_TOO_WIDE:{label}:{spread_pct:.2f}%>{self.max_spread_pct:.2f}%")
        if self.require_depth and depth_available < depth_needed:
            reasons.append(f"INSUFFICIENT_DEPTH:{label}:{depth_available}<{depth_needed}")
        if self.require_instrument_token and not instrument_token:
            reasons.append(f"MISSING_INSTRUMENT_TOKEN:{label}")
        if self.require_lot_size and not lot_size:
            reasons.append(f"MISSING_LOT_SIZE:{label}")
        if not fresh.approved:
            reasons.append(fresh.reason)
        quality = 100.0
        if ltp <= 0: quality -= 25
        if bid <= 0 or ask <= 0 or ask < bid: quality -= 25
        quality -= min(25, max(0.0, spread_pct - self.max_spread_pct) * 4)
        if self.require_depth and depth_available < depth_needed: quality -= 20
        if not instrument_token: quality -= 10
        if not lot_size: quality -= 10
        if not fresh.approved: quality -= 20
        return LegTruthSnapshot(
            label=str(label), instrument=str(getattr(leg, "instrument", "")), tradingsymbol=str(getattr(leg, "tradingsymbol", "") or row.get(f"{side}_tradingsymbol") or ""),
            exchange=str(getattr(leg, "exchange", "NFO") or "NFO"), instrument_token=instrument_token, expiry=str(getattr(leg, "expiry", "")), strike=strike,
            option_type=option_type, transaction=str(getattr(getattr(leg, "transaction", None), "value", getattr(leg, "transaction", ""))), quantity=qty, lot_size=lot_size,
            row_found=bool(row), ltp=round(ltp, 4), bid=round(bid, 4), ask=round(ask, 4), mid=round(mid, 4), bid_qty=bid_qty, ask_qty=ask_qty,
            depth_available=depth_available, quote_timestamp=fresh.timestamp, quote_age_seconds=fresh.age_seconds,
            broker_ltp=self._num(row.get(f"{side}_broker_ltp") or row.get(f"{side}_kite_ltp") or ltp), websocket_ltp=self._num(row.get(f"{side}_ws_ltp") or row.get(f"{side}_websocket_ltp")),
            broker_websocket_match_pct=None, quality_score=round(max(0.0, min(100.0, quality)), 2), status="PASS" if not reasons else "BLOCK", reasons=reasons,
        )

    @staticmethod
    def _find_row(rows: List[Dict[str, Any]], strike: float) -> Optional[Dict[str, Any]]:
        for row in rows:
            try:
                if abs(float(row.get("strike") or row.get("strike_price") or 0) - float(strike)) < 1e-9:
                    return row
            except Exception:
                continue
        return None

    @staticmethod
    def _num(value: Any) -> float:
        try:
            return float(value or 0.0)
        except Exception:
            return 0.0

    def _get(self, key: str, default: Any = None) -> Any:
        return getattr(self.settings, "get", lambda k, d=None: d)(key, default)
