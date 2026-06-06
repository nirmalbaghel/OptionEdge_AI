"""Professional Option Chain Pro data contract and builder.

Phase 16 dashboard-only aggregation. This module reads already-published
option-chain, OI, Greeks, IV and data-truth rows supplied by
RealtimeDashboardDataService. It never calls broker/Kite/Telegram APIs and
never recomputes strategy decisions or orders.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Iterable


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _first(*values: Any, default: Any = None) -> Any:
    for value in values:
        if value not in (None, "", "None", "null", [], {}):
            return value
    return default


def _safe_float(value: Any, default: float | None = None) -> float | None:
    try:
        if value in (None, "", "None", "null"):
            return default
        return float(value)
    except Exception:
        return default


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        if value in (None, "", "None", "null"):
            return default
        return int(float(value))
    except Exception:
        return default


def _upper(value: Any) -> str:
    return str(value or "").strip().upper()


def _record_symbol(record: dict[str, Any]) -> str:
    value = _first(record.get("instrument"), record.get("symbol"), record.get("selected_symbol"), record.get("underlying"), record.get("name"), default="")
    if value:
        text = str(value).upper()
        if "BANKNIFTY" in text:
            return "BANKNIFTY"
        if "NIFTY" in text:
            return "NIFTY"
        return text
    blob = " ".join(str(record.get(k, "")) for k in ("tradingsymbol", "message", "contract", "key"))
    up = blob.upper()
    if "BANKNIFTY" in up:
        return "BANKNIFTY"
    if "NIFTY" in up:
        return "NIFTY"
    return ""


def _for_symbol(rows: Iterable[dict[str, Any]] | None, symbol: str | None) -> list[dict[str, Any]]:
    normalized = [r for r in (rows or []) if isinstance(r, dict)]
    target = _upper(symbol)
    if not target or target == "ALL":
        return normalized
    return [r for r in normalized if not _record_symbol(r) or _record_symbol(r) == target]


def _latest(rows: Iterable[dict[str, Any]] | None) -> dict[str, Any]:
    normalized = [r for r in (rows or []) if isinstance(r, dict)]
    if not normalized:
        return {}
    return sorted(normalized, key=lambda r: str(_first(r.get("timestamp"), r.get("logged_at"), r.get("created_at"), r.get("chain_timestamp"), default="")))[-1]


def _side_value(row: dict[str, Any], side: str, *names: str) -> Any:
    side = side.lower()
    candidates: list[Any] = []
    for name in names:
        candidates.extend([
            row.get(f"{side}_{name}"),
            row.get(f"{side.upper()}_{name.upper()}"),
            row.get(f"{side}{name}"),
            row.get(f"{side.upper()}{name.upper()}"),
        ])
    if side == "ce":
        candidates.extend([row.get(f"call_{n}") for n in names] + [row.get(f"CALL_{n.upper()}") for n in names])
    if side == "pe":
        candidates.extend([row.get(f"put_{n}") for n in names] + [row.get(f"PUT_{n.upper()}") for n in names])
    return _first(*candidates, default=None)


def _spread_pct(bid: float | None, ask: float | None) -> float | None:
    if bid is None or ask is None or ask <= 0 or bid < 0:
        return None
    mid = (bid + ask) / 2.0
    if mid <= 0:
        return None
    return round(((ask - bid) / mid) * 100.0, 3)


def _liquidity_score(bid: float | None, ask: float | None, bid_qty: int, ask_qty: int, volume: int) -> float:
    spread = _spread_pct(bid, ask)
    score = 100.0
    if bid is None or ask is None or bid <= 0 or ask <= 0:
        return 0.0
    if spread is None:
        return 0.0
    if spread > 5:
        score -= min(45, spread * 3)
    if min(bid_qty, ask_qty) <= 0:
        score -= 30
    elif min(bid_qty, ask_qty) < 50:
        score -= 12
    if volume <= 0:
        score -= 18
    elif volume < 100:
        score -= 8
    return round(max(0.0, min(100.0, score)), 2)


@dataclass(frozen=True)
class OptionChainRow:
    strike: float | None
    ce_ltp: float | None = None
    ce_bid: float | None = None
    ce_ask: float | None = None
    ce_bid_qty: int = 0
    ce_ask_qty: int = 0
    ce_volume: int = 0
    ce_oi: int = 0
    ce_oi_change: int = 0
    ce_iv: float | None = None
    ce_delta: float | None = None
    ce_gamma: float | None = None
    ce_theta: float | None = None
    ce_vega: float | None = None
    ce_spread_pct: float | None = None
    ce_liquidity_score: float = 0.0
    pe_ltp: float | None = None
    pe_bid: float | None = None
    pe_ask: float | None = None
    pe_bid_qty: int = 0
    pe_ask_qty: int = 0
    pe_volume: int = 0
    pe_oi: int = 0
    pe_oi_change: int = 0
    pe_iv: float | None = None
    pe_delta: float | None = None
    pe_gamma: float | None = None
    pe_theta: float | None = None
    pe_vega: float | None = None
    pe_spread_pct: float | None = None
    pe_liquidity_score: float = 0.0
    atm_marker: str = ""
    row_data_status: str = "UNKNOWN"
    tradeability_status: str = "PARTIAL_DATA"
    rejection_reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class OptionChainProDataContract:
    selected_symbol: str
    selected_expiry: str
    available_expiries: list[str]
    atm_strike: float | None
    underlying_ltp: float | None
    chain_timestamp: str
    freshness_status: str
    data_truth_status: str
    partial_chain_warning: str
    rows: list[dict[str, Any]] = field(default_factory=list)
    summary: dict[str, Any] = field(default_factory=dict)
    top_oi: list[dict[str, Any]] = field(default_factory=list)
    top_oi_change: list[dict[str, Any]] = field(default_factory=list)
    pcr: float | None = None
    max_pain: float | None = None
    liquidity_summary: dict[str, Any] = field(default_factory=dict)
    rejection_warnings: list[str] = field(default_factory=list)
    source_contract: dict[str, Any] = field(default_factory=dict)
    empty_state: dict[str, Any] = field(default_factory=dict)
    drilldown_links: list[dict[str, str]] = field(default_factory=list)
    safety_contract: dict[str, Any] = field(default_factory=dict)
    generated_at: str = field(default_factory=_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class OptionChainProBuilder:
    """Build Option Chain Pro contracts from already-published rows only."""

    def build(
        self,
        *,
        selected_symbol: str | None,
        selected_expiry: str | None = None,
        option_chain_rows: list[dict[str, Any]] | None = None,
        options_intelligence_rows: list[dict[str, Any]] | None = None,
        greeks_rows: list[dict[str, Any]] | None = None,
        market_mood_rows: list[dict[str, Any]] | None = None,
        strike_insight_rows: list[dict[str, Any]] | None = None,
        unified_truth_rows: list[dict[str, Any]] | None = None,
        decision_option_rows: list[dict[str, Any]] | None = None,
    ) -> OptionChainProDataContract:
        symbol = _upper(selected_symbol) or "ALL"
        all_rows = []
        for group in (option_chain_rows, options_intelligence_rows, unified_truth_rows, strike_insight_rows, decision_option_rows, greeks_rows):
            all_rows.extend(_for_symbol(group, symbol))
        expiries = sorted({str(_first(r.get("expiry"), r.get("selected_expiry"), r.get("expiration"), default="")) for r in all_rows if _first(r.get("expiry"), r.get("selected_expiry"), r.get("expiration"), default="")})
        expiry = str(selected_expiry or (expiries[0] if expiries else ""))
        if expiry:
            scoped = [r for r in all_rows if str(_first(r.get("expiry"), r.get("selected_expiry"), r.get("expiration"), default=expiry)) == expiry]
        else:
            scoped = all_rows
        latest = _latest(scoped) or _latest(market_mood_rows) or _latest(unified_truth_rows)
        underlying_ltp = _safe_float(_first(latest.get("underlying_ltp"), latest.get("spot"), latest.get("spot_price"), latest.get("index_ltp"), latest.get("ltp_underlying"), default=None), None)
        chain_timestamp = str(_first(latest.get("chain_timestamp"), latest.get("timestamp"), latest.get("logged_at"), latest.get("created_at"), default=""))
        normalized = self._normalize_rows(scoped)
        atm = self._atm_strike(normalized, underlying_ltp)
        normalized = [self._mark_atm(row, atm).to_dict() for row in normalized]
        ce_oi_total = sum(_safe_int(r.get("ce_oi")) for r in normalized)
        pe_oi_total = sum(_safe_int(r.get("pe_oi")) for r in normalized)
        pcr = round(pe_oi_total / ce_oi_total, 3) if ce_oi_total else None
        top_oi = sorted(normalized, key=lambda r: max(_safe_int(r.get("ce_oi")), _safe_int(r.get("pe_oi"))), reverse=True)[:10]
        top_oi_change = sorted(normalized, key=lambda r: max(abs(_safe_int(r.get("ce_oi_change"))), abs(_safe_int(r.get("pe_oi_change")))), reverse=True)[:10]
        tradeable = [r for r in normalized if r.get("tradeability_status") == "TRADEABLE"]
        warnings = sorted({str(r.get("rejection_reason")) for r in normalized if r.get("rejection_reason")})
        avg_liq = round(sum(float(r.get("ce_liquidity_score") or 0) + float(r.get("pe_liquidity_score") or 0) for r in normalized) / (2 * len(normalized)), 2) if normalized else 0.0
        empty = not bool(normalized)
        partial_warning = "" if not normalized else ("PARTIAL_CHAIN_DATA_PRESENT" if any(r.get("row_data_status") != "COMPLETE" for r in normalized) else "")
        return OptionChainProDataContract(
            selected_symbol=symbol,
            selected_expiry=expiry,
            available_expiries=expiries,
            atm_strike=atm,
            underlying_ltp=underlying_ltp,
            chain_timestamp=chain_timestamp,
            freshness_status=str(_first(latest.get("freshness_status"), latest.get("quote_freshness"), default=("DATA_MISSING" if empty else "UNKNOWN"))).upper(),
            data_truth_status=str(_first(latest.get("data_truth_status"), latest.get("row_data_status"), latest.get("truth_status"), default=("DATA_MISSING" if empty else "PARTIAL"))).upper(),
            partial_chain_warning=("NO_PUBLISHED_OPTION_CHAIN_ROWS" if empty else partial_warning),
            rows=normalized,
            summary={
                "row_count": len(normalized),
                "tradeable_rows": len(tradeable),
                "watch_or_rejected_rows": max(0, len(normalized) - len(tradeable)),
                "ce_oi_total": ce_oi_total,
                "pe_oi_total": pe_oi_total,
                "selected_symbol": symbol,
                "selected_expiry": expiry,
            },
            top_oi=top_oi,
            top_oi_change=top_oi_change,
            pcr=pcr,
            max_pain=_safe_float(_first(latest.get("max_pain"), latest.get("max_pain_strike"), default=None), None),
            liquidity_summary={"average_liquidity_score": avg_liq, "tradeable_rows": len(tradeable), "unsafe_rows": len([r for r in normalized if str(r.get("tradeability_status", "")).startswith("UNSAFE")])},
            rejection_warnings=warnings,
            source_contract={
                "read_published_rows_only": True,
                "broker_kite_call": False,
                "telegram_api_call": False,
                "order_api_call": False,
                "decision_recompute_from_dashboard": False,
                "fake_dummy_values": False,
                "source_layers": ["option_chain_snapshots", "options_intelligence", "unified_option_chain_truth", "oi_greeks_market_mood", "strike_insights"],
            },
            empty_state={
                "is_empty": empty,
                "safe_state": "DATA_MISSING" if empty else "DATA_AVAILABLE",
                "message": "No published option-chain rows are available for this symbol/expiry. Dashboard does not generate fake rows." if empty else "Published option-chain rows available.",
                "fake_rows": False,
            },
            drilldown_links=[
                {"title": "Strategy Payoff + Scenario Matrix", "page_id": "strategyscenario", "description": "Evaluate payoff and scenario risk for selected/open strategy."},
                {"title": "Position Risk Monitor", "page_id": "positionrisk", "description": "Review open position risk and protection truth."},
            ],
            safety_contract={
                "read_published_rows_only": True,
                "broker_kite_call": False,
                "telegram_api_call": False,
                "order_api_call": False,
                "decision_recompute_from_dashboard": False,
                "fake_dummy_values": False,
            },
        )

    def _normalize_rows(self, rows: list[dict[str, Any]]) -> list[OptionChainRow]:
        by_strike: dict[float, dict[str, Any]] = {}
        for row in rows:
            strike = _safe_float(_first(row.get("strike"), row.get("strike_price"), row.get("Strike"), default=None), None)
            if strike is None:
                continue
            item = by_strike.setdefault(float(strike), {})
            option_type = _upper(_first(row.get("option_type"), row.get("instrument_type"), row.get("right"), row.get("ce_pe"), default=""))
            if option_type in {"CE", "CALL"} and not any(str(k).lower().startswith("ce_") for k in row):
                item.update(self._single_side_to_row(row, "ce"))
            elif option_type in {"PE", "PUT"} and not any(str(k).lower().startswith("pe_") for k in row):
                item.update(self._single_side_to_row(row, "pe"))
            else:
                item.update(row)
            item["strike"] = strike
        normalized: list[OptionChainRow] = []
        for strike in sorted(by_strike):
            r = by_strike[strike]
            ce_bid = _safe_float(_side_value(r, "ce", "bid"), None)
            ce_ask = _safe_float(_side_value(r, "ce", "ask"), None)
            pe_bid = _safe_float(_side_value(r, "pe", "bid"), None)
            pe_ask = _safe_float(_side_value(r, "pe", "ask"), None)
            ce_bid_qty = _safe_int(_side_value(r, "ce", "bid_qty", "bid_quantity", "depth_buy_qty"))
            ce_ask_qty = _safe_int(_side_value(r, "ce", "ask_qty", "ask_quantity", "depth_sell_qty"))
            pe_bid_qty = _safe_int(_side_value(r, "pe", "bid_qty", "bid_quantity", "depth_buy_qty"))
            pe_ask_qty = _safe_int(_side_value(r, "pe", "ask_qty", "ask_quantity", "depth_sell_qty"))
            ce_volume = _safe_int(_side_value(r, "ce", "volume", "vol"))
            pe_volume = _safe_int(_side_value(r, "pe", "volume", "vol"))
            ce_spread = _spread_pct(ce_bid, ce_ask)
            pe_spread = _spread_pct(pe_bid, pe_ask)
            ce_liq = _liquidity_score(ce_bid, ce_ask, ce_bid_qty, ce_ask_qty, ce_volume)
            pe_liq = _liquidity_score(pe_bid, pe_ask, pe_bid_qty, pe_ask_qty, pe_volume)
            row_status = str(_first(r.get("row_data_status"), r.get("data_status"), r.get("data_truth_status"), default="UNKNOWN")).upper()
            tradeability, reason = classify_tradeability(
                ce_bid=ce_bid, ce_ask=ce_ask, ce_bid_qty=ce_bid_qty, ce_ask_qty=ce_ask_qty, ce_volume=ce_volume,
                pe_bid=pe_bid, pe_ask=pe_ask, pe_bid_qty=pe_bid_qty, pe_ask_qty=pe_ask_qty, pe_volume=pe_volume,
                ce_spread_pct=ce_spread, pe_spread_pct=pe_spread, row_data_status=row_status,
                freshness_status=str(_first(r.get("freshness_status"), r.get("quote_freshness"), default="UNKNOWN")),
            )
            normalized.append(OptionChainRow(
                strike=strike,
                ce_ltp=_safe_float(_side_value(r, "ce", "ltp", "last_price"), None),
                ce_bid=ce_bid, ce_ask=ce_ask, ce_bid_qty=ce_bid_qty, ce_ask_qty=ce_ask_qty,
                ce_volume=ce_volume, ce_oi=_safe_int(_side_value(r, "ce", "oi", "open_interest")), ce_oi_change=_safe_int(_side_value(r, "ce", "oi_change", "change_oi", "oi_day_change")),
                ce_iv=_safe_float(_side_value(r, "ce", "iv", "implied_volatility"), None), ce_delta=_safe_float(_side_value(r, "ce", "delta"), None), ce_gamma=_safe_float(_side_value(r, "ce", "gamma"), None), ce_theta=_safe_float(_side_value(r, "ce", "theta"), None), ce_vega=_safe_float(_side_value(r, "ce", "vega"), None),
                ce_spread_pct=ce_spread, ce_liquidity_score=ce_liq,
                pe_ltp=_safe_float(_side_value(r, "pe", "ltp", "last_price"), None),
                pe_bid=pe_bid, pe_ask=pe_ask, pe_bid_qty=pe_bid_qty, pe_ask_qty=pe_ask_qty,
                pe_volume=pe_volume, pe_oi=_safe_int(_side_value(r, "pe", "oi", "open_interest")), pe_oi_change=_safe_int(_side_value(r, "pe", "oi_change", "change_oi", "oi_day_change")),
                pe_iv=_safe_float(_side_value(r, "pe", "iv", "implied_volatility"), None), pe_delta=_safe_float(_side_value(r, "pe", "delta"), None), pe_gamma=_safe_float(_side_value(r, "pe", "gamma"), None), pe_theta=_safe_float(_side_value(r, "pe", "theta"), None), pe_vega=_safe_float(_side_value(r, "pe", "vega"), None),
                pe_spread_pct=pe_spread, pe_liquidity_score=pe_liq,
                row_data_status="COMPLETE" if row_status in {"UNKNOWN", "OK", "PASS", "SAFE"} and ce_bid and ce_ask and pe_bid and pe_ask else row_status,
                tradeability_status=tradeability,
                rejection_reason=reason,
            ))
        return normalized

    def _single_side_to_row(self, row: dict[str, Any], side: str) -> dict[str, Any]:
        mapped: dict[str, Any] = {}
        keys = {
            "ltp": ("ltp", "last_price"), "bid": ("bid",), "ask": ("ask",), "bid_qty": ("bid_qty", "bid_quantity"),
            "ask_qty": ("ask_qty", "ask_quantity"), "volume": ("volume", "vol"), "oi": ("oi", "open_interest"),
            "oi_change": ("oi_change", "change_oi"), "iv": ("iv", "implied_volatility"), "delta": ("delta",),
            "gamma": ("gamma",), "theta": ("theta",), "vega": ("vega",),
        }
        for out, candidates in keys.items():
            mapped[f"{side}_{out}"] = _first(*(row.get(k) for k in candidates), default=None)
        for k in ("expiry", "timestamp", "freshness_status", "row_data_status", "data_truth_status", "underlying_ltp"):
            if k in row:
                mapped[k] = row.get(k)
        return mapped

    def _atm_strike(self, rows: list[OptionChainRow], underlying_ltp: float | None) -> float | None:
        strikes = [r.strike for r in rows if r.strike is not None]
        if not strikes:
            return None
        if underlying_ltp is None:
            return strikes[len(strikes) // 2]
        return min(strikes, key=lambda s: abs(float(s) - float(underlying_ltp)))

    def _mark_atm(self, row: OptionChainRow, atm: float | None) -> OptionChainRow:
        if atm is None or row.strike is None or float(row.strike) != float(atm):
            return row
        data = row.to_dict()
        data["atm_marker"] = "ATM"
        return OptionChainRow(**data)


def classify_tradeability(
    *,
    ce_bid: float | None,
    ce_ask: float | None,
    ce_bid_qty: int,
    ce_ask_qty: int,
    ce_volume: int,
    pe_bid: float | None,
    pe_ask: float | None,
    pe_bid_qty: int,
    pe_ask_qty: int,
    pe_volume: int,
    ce_spread_pct: float | None,
    pe_spread_pct: float | None,
    row_data_status: str = "UNKNOWN",
    freshness_status: str = "UNKNOWN",
) -> tuple[str, str]:
    row_status = _upper(row_data_status)
    fresh = _upper(freshness_status)
    if row_status in {"UNSAFE", "DATA_UNSAFE", "FAILED", "INVALID"}:
        return "UNSAFE_DATA", row_status
    if fresh in {"STALE", "STALE_QUOTE", "DATA_STALE", "EXPIRED"}:
        return "STALE_QUOTE", "STALE_QUOTE"
    if any(v is None or v <= 0 for v in (ce_bid, ce_ask, pe_bid, pe_ask)):
        return "MISSING_BID_ASK", "MISSING_BID_ASK"
    if row_status in {"PARTIAL", "PARTIAL_DATA", "INCOMPLETE"}:
        return "PARTIAL_DATA", row_status
    if max(ce_spread_pct or 0, pe_spread_pct or 0) > 5.0:
        return "WIDE_SPREAD", "BID_ASK_SPREAD_TOO_WIDE"
    if min(ce_bid_qty, ce_ask_qty, pe_bid_qty, pe_ask_qty) <= 0:
        return "LOW_DEPTH", "BID_ASK_DEPTH_MISSING"
    if ce_volume <= 0 or pe_volume <= 0:
        return "LOW_VOLUME", "VOLUME_MISSING"
    if min(ce_bid_qty, ce_ask_qty, pe_bid_qty, pe_ask_qty) < 50 or min(ce_volume, pe_volume) < 100:
        return "WATCH", "LIQUIDITY_WATCH"
    return "TRADEABLE", ""


def build_option_chain_pro(**kwargs: Any) -> OptionChainProDataContract:
    return OptionChainProBuilder().build(**kwargs)
