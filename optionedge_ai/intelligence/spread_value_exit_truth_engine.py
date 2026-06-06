from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple


def _get(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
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


def _as_bool_false(value: Any) -> bool:
    return str(value).strip().upper() in {"NO", "FALSE", "MISSING", "UNVERIFIED", "FAIL", "FAILED", "0"}


def _upper(value: Any) -> str:
    return str(value or "").strip().upper()


def _leg_transaction(leg: Any) -> str:
    raw = _upper(_get(leg, "transaction", _get(leg, "transaction_type", _get(leg, "side", "BUY"))))
    if raw in {"SELL", "S", "SLD", "SELL_TO_OPEN", "SHORT"} or "SELL" in raw:
        return "SELL"
    return "BUY"


def _leg_symbol(leg: Any) -> str:
    return str(_get(leg, "tradingsymbol", _get(leg, "trading_symbol", _get(leg, "symbol", ""))) or "")


def _leg_quantity(leg: Any) -> int:
    return abs(_safe_int(_get(leg, "open_quantity", _get(leg, "quantity", _get(leg, "qty", 0))), 0))


@dataclass(frozen=True)
class SpreadValueExitTruthResult:
    exit_truth_state: str
    exit_required: bool = False
    exit_reason: str = ""
    urgency: str = "LOW"
    exit_qty_pct: float = 0.0
    next_exit_action: str = "HOLD"
    spread_value_truth_status: str = "UNKNOWN"
    entry_spread_value: Optional[float] = None
    current_spread_value: Optional[float] = None
    executable_liquidation_value: Optional[float] = None
    executable_close_cost: Optional[float] = None
    spread_loss_pct: Optional[float] = None
    spread_profit_pct: Optional[float] = None
    theta_burn_rate: Optional[float] = None
    iv_crush_status: str = "UNKNOWN"
    time_in_trade_minutes: Optional[float] = None
    no_progress_duration_minutes: Optional[float] = None
    unsafe_position_reason: str = ""
    protection_status: str = "UNKNOWN"
    fill_verification_status: str = "UNKNOWN"
    position_match_status: str = "UNKNOWN"
    fallback_used: bool = False
    warnings: List[str] = field(default_factory=list)
    metrics: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class SpreadValueExitTruthEngine:
    """True executable exit truth for open option positions.

    This engine is intentionally conservative.  It computes what a multi-leg
    position can be liquidated/closed for *now* using the side of the market a
    real exit would hit: long legs exit at bid; short legs close at ask.  If that
    truth is stale/missing or protection/fill truth is unsafe, passive HOLD is
    not allowed.
    """

    def __init__(self, settings: Any = None) -> None:
        self.settings = settings

    def _cfg(self, key: str, default: Any) -> Any:
        getter = getattr(self.settings, "get", None)
        return getter(key, default) if callable(getter) else default

    def evaluate(
        self,
        *,
        position: Dict[str, Any] | Any,
        market_context: Optional[Dict[str, Any]] = None,
        premium_context: Optional[Dict[str, Any]] = None,
    ) -> SpreadValueExitTruthResult:
        market_context = market_context or {}
        premium_context = premium_context or {}
        position_dict = position if isinstance(position, dict) else getattr(position, "__dict__", {})

        protection = _upper(_first(position_dict, market_context, "protection_status", "broker_protection_status", "sl_verified", "target_verified", default="UNKNOWN"))
        fill = _upper(_first(position_dict, market_context, "fill_verified", "fill_verification_status", "broker_fill_verified", default="UNKNOWN"))
        mismatch = bool(_first(position_dict, market_context, "position_mismatch", "broker_position_mismatch", default=False)) or _upper(_first(position_dict, market_context, "position_match_status", default="")) in {"MISMATCH", "DESYNC", "NO"}

        if mismatch:
            return self._unsafe("UNSAFE_POSITION_MISMATCH", "Broker/internal position mismatch; HOLD is unsafe until reconciliation completes.", protection, fill, position_match_status="MISMATCH")
        if protection in {"MISSING", "NO", "FALSE", "UNVERIFIED", "FAILED", "FAIL"}:
            return self._unsafe("UNSAFE_PROTECTION_MISSING", "Protection/SL/target verification is missing; block HOLD/new-trade flow until repaired.", protection, fill)
        if fill in {"NO", "FALSE", "UNVERIFIED", "FAILED", "FAIL"}:
            return self._unsafe("UNSAFE_FILL_UNVERIFIED", "Fill verification is not confirmed; open-position HOLD is unsafe.", protection, fill)

        legs = list(_get(position, "legs", position_dict.get("legs", [])) or [])
        quotes = self._quote_map(position_dict, market_context)
        strategy = str(_first(position_dict, market_context, "strategy", "strategy_name", "selected_strategy", default="") or "")
        entry = _safe_float(_first(position_dict, market_context, "entry_spread_value", "entry_price", "avg_entry", "entry_debit", "entry_credit"), None)
        explicit_current = _safe_float(_first(position_dict, market_context, "current_spread_value", "current_price", "ltp", "current_debit", "current_credit"), None)
        if entry is None and legs:
            entry = self._entry_value_from_legs(legs)
        # Preserve existing advanced-exit behavior for legacy position records
        # that do not carry legs yet already publish entry/current spread fields.
        # This is a labelled fallback, not a silent truth claim.
        if not legs and entry is not None and explicit_current is not None:
            executable_liq, close_cost, quote_warnings, quote_metrics = None, None, [], {"quote_truth": "FALLBACK_ENTRY_CURRENT_SPREAD_FIELDS", "leg_count": 0}
        else:
            executable_liq, close_cost, quote_warnings, quote_metrics = self._current_executable_value(legs, quotes, strategy)

        if quote_warnings:
            return SpreadValueExitTruthResult(
                exit_truth_state="UNSAFE_STALE_LEG_QUOTE",
                exit_required=True,
                exit_reason="; ".join(quote_warnings[:3]),
                urgency="HIGH",
                exit_qty_pct=0.0,
                next_exit_action="BLOCK_HOLD_VERIFY_QUOTES",
                spread_value_truth_status="UNSAFE_STALE_LEG_QUOTE",
                entry_spread_value=entry,
                executable_liquidation_value=executable_liq,
                executable_close_cost=close_cost,
                protection_status=protection or "UNKNOWN",
                fill_verification_status=fill or "UNKNOWN",
                position_match_status="MATCHED",
                warnings=quote_warnings,
                metrics=quote_metrics,
            )

        debit_like = self._is_debit_like(strategy, entry, legs)
        current = executable_liq if debit_like else close_cost
        if current is None:
            current = explicit_current
            fallback_used = current is not None
            truth_status = "FALLBACK_ENTRY_CURRENT_SPREAD_FIELDS" if fallback_used else "UNAVAILABLE"
        else:
            fallback_used = False
            truth_status = "TRUE_LONG_BID_SHORT_ASK" if debit_like else "TRUE_SHORT_ASK_HEDGE_BID"

        if entry is None or entry <= 0 or current is None:
            return SpreadValueExitTruthResult(
                exit_truth_state="HOLD_SAFE" if current is not None else "UNSAFE_STALE_LEG_QUOTE",
                exit_required=current is None,
                exit_reason="Position can continue with available exit truth." if current is not None else "Current executable spread value is unavailable.",
                urgency="LOW" if current is not None else "HIGH",
                exit_qty_pct=0.0,
                next_exit_action="HOLD" if current is not None else "BLOCK_HOLD_VERIFY_QUOTES",
                spread_value_truth_status=truth_status,
                entry_spread_value=entry,
                current_spread_value=current,
                executable_liquidation_value=executable_liq,
                executable_close_cost=close_cost,
                protection_status=protection or "UNKNOWN",
                fill_verification_status=fill or "UNKNOWN",
                position_match_status="MATCHED",
                fallback_used=fallback_used,
                warnings=[] if current is not None else ["SPREAD_VALUE_UNAVAILABLE"],
                metrics=quote_metrics,
            )

        # For debit spreads, current lower than entry is loss. For credit spreads,
        # current close cost higher than entry credit is loss.
        if debit_like:
            loss_pct = max(0.0, (entry - current) / entry) * 100.0
            profit_pct = max(0.0, (current - entry) / entry) * 100.0
        else:
            loss_pct = max(0.0, (current - entry) / entry) * 100.0
            profit_pct = max(0.0, (entry - current) / entry) * 100.0

        stop_pct = float(self._cfg("exit_intelligence.spread_stop_loss_pct", 0.40) or 0.40) * 100.0
        collapse_pct = float(self._cfg("exit_intelligence.spread_collapse_exit_pct", 0.80) or 0.80) * 100.0
        theta_state = _upper(_first(position_dict, premium_context, "premium_decay_risk", "theta_risk_status", default=""))
        iv_state = _upper(_first(position_dict, premium_context, "iv_crush_status", "iv_status", default="UNKNOWN"))
        time_in_trade = _safe_float(_first(position_dict, market_context, "time_in_trade_minutes", "minutes_in_trade"), None)
        no_progress = _safe_float(_first(position_dict, market_context, "no_progress_duration_minutes", "no_progress_minutes"), None)

        if loss_pct >= collapse_pct:
            state = "EXIT_CRITICAL_COLLAPSE"
            reason = f"Spread value collapsed {round(loss_pct, 2)}% from entry; HOLD is not allowed."
            urgency = "CRITICAL"
        elif loss_pct >= stop_pct:
            state = "EXIT_SPREAD_STOP"
            reason = f"Spread stop hit: loss {round(loss_pct, 2)}% from entry."
            urgency = "HIGH"
        elif theta_state in {"HIGH", "EXTREME", "SAME_DAY_THETA_DOMINANCE"} and loss_pct > 0:
            state = "EXIT_THETA_BURN"
            reason = "Theta/premium decay is high while spread is losing value."
            urgency = "HIGH"
        elif iv_state in {"HIGH", "EXTREME", "IV_CRUSH", "CRUSH"} and loss_pct > 0:
            state = "EXIT_IV_CRUSH"
            reason = "IV crush risk is damaging spread value."
            urgency = "HIGH"
        elif bool(_first(position_dict, market_context, "underlying_invalidation", "structure_break", "vwap_break_against_position", default=False)):
            state = "EXIT_UNDERLYING_INVALIDATION"
            reason = "Underlying structure invalidated the position."
            urgency = "HIGH"
        elif no_progress is not None and no_progress >= float(self._cfg("exit_intelligence.no_progress_stop_minutes", 45) or 45):
            state = "EXIT_NO_PROGRESS"
            reason = f"No-progress stop reached after {round(no_progress, 1)} minutes."
            urgency = "MEDIUM"
        elif time_in_trade is not None and time_in_trade >= float(self._cfg("exit_intelligence.time_stop_minutes", 180) or 180):
            state = "EXIT_TIME_STOP"
            reason = f"Time stop reached after {round(time_in_trade, 1)} minutes."
            urgency = "MEDIUM"
        else:
            state = "HOLD_SAFE"
            reason = "Position can continue; true spread-value exit truth is safe."
            urgency = "LOW"

        exit_required = state != "HOLD_SAFE"
        return SpreadValueExitTruthResult(
            exit_truth_state=state,
            exit_required=exit_required,
            exit_reason=reason,
            urgency=urgency,
            exit_qty_pct=100.0 if exit_required else 0.0,
            next_exit_action="EXIT_NOW" if exit_required and urgency in {"HIGH", "CRITICAL"} else ("EXIT_REVIEW" if exit_required else "HOLD"),
            spread_value_truth_status=truth_status,
            entry_spread_value=round(entry, 4) if entry is not None else None,
            current_spread_value=round(current, 4) if current is not None else None,
            executable_liquidation_value=round(executable_liq, 4) if executable_liq is not None else None,
            executable_close_cost=round(close_cost, 4) if close_cost is not None else None,
            spread_loss_pct=round(loss_pct, 4),
            spread_profit_pct=round(profit_pct, 4),
            theta_burn_rate=_safe_float(_first(position_dict, premium_context, "theta_burn_rate", "theta_per_minute"), None),
            iv_crush_status=iv_state or "UNKNOWN",
            time_in_trade_minutes=time_in_trade,
            no_progress_duration_minutes=no_progress,
            protection_status=protection or "UNKNOWN",
            fill_verification_status=fill or "UNKNOWN",
            position_match_status="MATCHED",
            fallback_used=fallback_used,
            warnings=(["FALLBACK_ADVANCED_EXIT_INTELLIGENCE_USED"] if fallback_used else []),
            metrics=quote_metrics,
        )

    def _unsafe(self, state: str, reason: str, protection: str, fill: str, position_match_status: str = "MATCHED") -> SpreadValueExitTruthResult:
        return SpreadValueExitTruthResult(
            exit_truth_state=state,
            exit_required=True,
            exit_reason=reason,
            urgency="CRITICAL" if state == "UNSAFE_POSITION_MISMATCH" else "HIGH",
            exit_qty_pct=0.0,
            next_exit_action="BLOCK_HOLD_REPAIR_POSITION_STATE",
            spread_value_truth_status=state,
            unsafe_position_reason=reason,
            protection_status=protection or "UNKNOWN",
            fill_verification_status=fill or "UNKNOWN",
            position_match_status=position_match_status,
            warnings=[state],
        )

    def _quote_map(self, position: Dict[str, Any], market_context: Dict[str, Any]) -> Dict[str, Any]:
        quotes = {}
        for src in (position.get("quotes"), position.get("leg_quotes"), market_context.get("quotes"), market_context.get("leg_quotes"), market_context.get("broker_prices")):
            if isinstance(src, dict):
                quotes.update(src)
        return quotes

    def _quote_for_leg(self, leg: Any, quotes: Dict[str, Any]) -> Dict[str, Any]:
        sym = _leg_symbol(leg)
        raw = quotes.get(sym, {}) if sym else {}
        if not isinstance(raw, dict):
            raw = {"ltp": raw}
        merged = {**raw}
        # leg-level values override quote map only when explicit.
        for key in ("bid", "ask", "best_bid", "best_ask", "bid_price", "ask_price", "current_bid", "current_ask", "bid_qty", "ask_qty", "quote_age_seconds", "is_stale"):
            v = _get(leg, key, None)
            if v not in (None, ""):
                merged[key] = v
        return merged

    def _current_executable_value(self, legs: Iterable[Any], quotes: Dict[str, Any], strategy: str) -> Tuple[Optional[float], Optional[float], List[str], Dict[str, Any]]:
        legs = list(legs or [])
        if not legs:
            return None, None, ["NO_LEGS_FOR_TRUE_SPREAD_VALUE"], {"leg_count": 0}
        max_age = float(self._cfg("exit_intelligence.max_leg_quote_age_seconds", 10) or 10)
        liquidation = 0.0
        warnings: List[str] = []
        leg_rows: List[Dict[str, Any]] = []
        for leg in legs:
            q = self._quote_for_leg(leg, quotes)
            bid = _safe_float(_first(q, {}, "bid", "best_bid", "bid_price", "current_bid"), None)
            ask = _safe_float(_first(q, {}, "ask", "best_ask", "ask_price", "current_ask"), None)
            age = _safe_float(_first(q, {}, "quote_age_seconds", "age_seconds"), None)
            stale = bool(_first(q, {}, "is_stale", "stale", default=False)) or (age is not None and age > max_age)
            sym = _leg_symbol(leg) or str(_get(leg, "instrument", "UNKNOWN"))
            tx = _leg_transaction(leg)
            if stale:
                warnings.append(f"STALE_LEG_QUOTE:{sym}")
            if tx == "BUY" and (bid is None or bid <= 0):
                warnings.append(f"MISSING_LONG_LEG_BID:{sym}")
            if tx == "SELL" and (ask is None or ask <= 0):
                warnings.append(f"MISSING_SHORT_LEG_ASK:{sym}")
            if tx == "BUY" and bid is not None:
                liquidation += bid
            elif tx == "SELL" and ask is not None:
                liquidation -= ask
            leg_rows.append({"symbol": sym, "transaction": tx, "bid": bid, "ask": ask, "age_seconds": age, "stale": stale})
        if warnings:
            return (round(liquidation, 4) if liquidation else None), None, warnings, {"legs": leg_rows, "quote_truth": "UNSAFE"}
        liq = round(liquidation, 4)
        close_cost = round(max(0.0, -liq), 4)
        return liq, close_cost, [], {"legs": leg_rows, "quote_truth": "EXECUTABLE_BID_ASK", "strategy": strategy}

    def _entry_value_from_legs(self, legs: Iterable[Any]) -> Optional[float]:
        legs = list(legs or [])
        if not legs:
            return None
        total = 0.0
        for leg in legs:
            price = _safe_float(_get(leg, "entry_price", _get(leg, "price", _get(leg, "avg_price", 0.0))), 0.0) or 0.0
            total += price if _leg_transaction(leg) == "BUY" else -price
        return round(abs(total), 4) if total < 0 else round(total, 4)

    def _is_debit_like(self, strategy: str, entry: Optional[float], legs: Iterable[Any]) -> bool:
        s = str(strategy or "").lower()
        if any(x in s for x in ("bull_call", "bear_put", "debit", "long_call_spread", "long_put_spread")):
            return True
        if any(x in s for x in ("credit", "short_call_spread", "short_put_spread")):
            return False
        return True if entry is None else entry >= 0


def _first(*sources: Dict[str, Any], default: Any = None) -> Any:
    if sources and isinstance(sources[-1], str):
        # not used; keep simple explicit usage below
        pass
    return default

# overload-friendly helper used with explicit dictionaries and keys.
def _first(a: Dict[str, Any], b: Dict[str, Any], *keys: str, default: Any = None) -> Any:  # type: ignore[no-redef]
    for key in keys:
        for source in (a, b):
            if isinstance(source, dict) and key in source and source.get(key) not in (None, ""):
                return source.get(key)
    return default
