from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional


def _get(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _safe_float(value: Any, default: float = 0.0) -> float:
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


def leg_transaction(leg: Any) -> str:
    tx = str(_get(leg, "transaction", _get(leg, "transaction_type", _get(leg, "side", "BUY"))) or "BUY").upper()
    if tx in {"B", "BOT", "BUY_TO_OPEN"}:
        return "BUY"
    if tx in {"S", "SLD", "SELL_TO_OPEN"}:
        return "SELL"
    return "SELL" if "SELL" in tx else "BUY"


def leg_sign(leg: Any) -> int:
    return 1 if leg_transaction(leg) == "BUY" else -1


def leg_quantity(leg: Any, *, open_qty: bool = False) -> int:
    if open_qty:
        q = _get(leg, "open_quantity", None)
        if q not in (None, "", "None", "null"):
            return abs(_safe_int(q, 0))
    return abs(_safe_int(_get(leg, "quantity", _get(leg, "qty", 0)), 0))


def leg_entry_price(leg: Any) -> float:
    return _safe_float(_get(leg, "entry_price", _get(leg, "price", _get(leg, "avg_price", 0.0))), 0.0)


def leg_last_price(leg: Any) -> float:
    return _safe_float(_get(leg, "last_price", _get(leg, "current_price", _get(leg, "ltp", 0.0))), 0.0)


def leg_symbol(leg: Any) -> str:
    return str(_get(leg, "tradingsymbol", _get(leg, "trading_symbol", _get(leg, "symbol", ""))) or "")


def strategy_unit_quantity(legs: Iterable[Any], *, open_qty: bool = False) -> int:
    qtys = [leg_quantity(l, open_qty=open_qty) for l in legs or [] if leg_quantity(l, open_qty=open_qty) > 0]
    return min(qtys) if qtys else 0


def signed_net_price_per_unit(legs: Iterable[Any], price_key: str = "entry_price", *, open_qty: bool = False) -> float:
    legs = list(legs or [])
    unit_qty = strategy_unit_quantity(legs, open_qty=open_qty) or 1
    total = 0.0
    for leg in legs:
        qty = leg_quantity(leg, open_qty=open_qty) or unit_qty
        if price_key == "last_price":
            price = leg_last_price(leg)
        else:
            price = leg_entry_price(leg)
        total += leg_sign(leg) * price * qty
    return round(total / unit_qty, 4) if unit_qty else round(total, 4)


def gross_abs_premium(legs: Iterable[Any], price_key: str = "entry_price") -> float:
    total = 0.0
    for leg in legs or []:
        price = leg_last_price(leg) if price_key == "last_price" else leg_entry_price(leg)
        total += abs(price * max(leg_quantity(leg), 1))
    return round(total, 2)


def price_status_for_legs(legs: Iterable[Any], broker_prices: Optional[Dict[str, float]] = None) -> str:
    legs = list(legs or [])
    if not legs:
        return "NO_LEGS"
    broker_prices = broker_prices or {}
    missing = []
    zero = []
    stale = []
    for leg in legs:
        sym = leg_symbol(leg)
        broker_price = _safe_float(broker_prices.get(sym), 0.0) if sym else 0.0
        last = leg_last_price(leg)
        if sym and sym not in broker_prices:
            stale.append(sym)
        if broker_price <= 0 and last <= 0:
            missing.append(sym or "UNKNOWN")
        elif broker_price == 0 and sym in broker_prices:
            zero.append(sym or "UNKNOWN")
    if missing:
        return "LIVE_PRICE_MISSING"
    if zero:
        return "ZERO_LTP_IGNORED"
    if stale:
        return "STALE_LAST_KNOWN"
    return "LIVE"


def is_debit_strategy(strategy: str, legs: Iterable[Any]) -> bool:
    strategy_l = str(strategy or "").lower()
    if any(x in strategy_l for x in ("bull_call", "bear_put", "long", "debit")):
        return True
    return signed_net_price_per_unit(legs, "entry_price") > 0


@dataclass
class PositionPriceSnapshot:
    entry_spread_value: float
    current_spread_value: float
    spread_qty: int
    leg_qty_total: int
    unrealized_pnl: float
    price_status: str
    pnl_reliability: str
    mtm_source: str
    warning: str = ""
    buy_leg_current: str = ""
    sell_leg_current: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def build_position_price_snapshot(
    legs: Iterable[Any],
    *,
    strategy: str = "",
    broker_prices: Optional[Dict[str, float]] = None,
    realized_pnl: float = 0.0,
    source: str = "last_known_leg_price",
) -> PositionPriceSnapshot:
    legs = list(legs or [])
    broker_prices = broker_prices or {}

    # Apply broker prices only when positive. A zero quote is a missing/invalid
    # quote for options MTM and must not create a false full-loss display.
    for leg in legs:
        sym = leg_symbol(leg)
        if sym and _safe_float(broker_prices.get(sym), 0.0) > 0:
            try:
                setattr(leg, "last_price", _safe_float(broker_prices[sym]))
            except Exception:
                if isinstance(leg, dict):
                    leg["last_price"] = _safe_float(broker_prices[sym])

    spread_qty = strategy_unit_quantity(legs, open_qty=True) or strategy_unit_quantity(legs) or 0
    leg_qty_total = sum(leg_quantity(l, open_qty=True) or leg_quantity(l) for l in legs)
    entry = signed_net_price_per_unit(legs, "entry_price", open_qty=False)
    current = signed_net_price_per_unit(legs, "last_price", open_qty=True)
    status = price_status_for_legs(legs, broker_prices)
    warning = ""
    reliability = "OK" if status == "LIVE" else "WARNING"

    # Debit spreads cannot be worth less than zero in a normal quote model.
    # Negative values usually indicate stale/crossed per-leg LTPs; keep the raw
    # diagnostic in the warning but do not use it as a clean dashboard price.
    if is_debit_strategy(strategy, legs) and current < 0:
        warning = f"Debit spread current value is negative ({current}); quotes may be crossed/stale."
        status = "CROSSED_OR_STALE_LTP"
        reliability = "INVALID"

    if current <= 0 and status in {"LIVE_PRICE_MISSING", "ZERO_LTP_IGNORED", "NO_LEGS"}:
        reliability = "INVALID"
        warning = warning or "Current spread value is unavailable; MTM should not be trusted."

    pnl = round((current - entry) * spread_qty, 2) if spread_qty and reliability != "INVALID" else 0.0
    buy = []
    sell = []
    for leg in legs:
        label = leg_symbol(leg) or f"{_get(leg,'instrument','')} {_get(leg,'strike','')} {_get(leg,'option_type','')}".strip()
        txt = f"{label}: {leg_last_price(leg):g}" if leg_last_price(leg) > 0 else f"{label}: —"
        if leg_transaction(leg) == "SELL":
            sell.append(txt)
        else:
            buy.append(txt)
    return PositionPriceSnapshot(
        entry_spread_value=round(entry, 4),
        current_spread_value=round(current, 4) if reliability != "INVALID" else round(current, 4),
        spread_qty=spread_qty,
        leg_qty_total=leg_qty_total,
        unrealized_pnl=pnl,
        price_status=status,
        pnl_reliability=reliability,
        mtm_source=source,
        warning=warning,
        buy_leg_current=" | ".join(buy),
        sell_leg_current=" | ".join(sell),
    )



def _vertical_width_value(legs: Iterable[Any]) -> float:
    legs = list(legs or [])
    if len(legs) != 2:
        return 0.0
    try:
        a, b = legs
        same_expiry = str(_get(a, "expiry", "")) == str(_get(b, "expiry", ""))
        same_type = str(_get(a, "option_type", "")).upper() == str(_get(b, "option_type", "")).upper()
        if not (same_expiry and same_type):
            return 0.0
        return abs(_safe_float(_get(a, "strike", 0.0)) - _safe_float(_get(b, "strike", 0.0)))
    except Exception:
        return 0.0


def strategy_required_capital(
    legs: Iterable[Any],
    *,
    strategy: str = "",
    short_option_margin_multiplier: float = 6.0,
) -> Dict[str, Any]:
    """Return realistic capital blocked by one strategy-unit position.

    This is deliberately conservative but avoids the previous fatal bug where a
    debit spread was charged as BUY premium + short-option margin. In PAPER mode
    this amount is the virtual cash blocked immediately after the trade opens.

    Rules:
    - Net-debit defined-risk spreads block the net debit paid.
    - Net-credit vertical spreads block max loss = width - credit.
    - Naked/complex short-vol structures fall back to short-premium × margin.
    - Long-only structures block buy premium.
    """
    legs = list(legs or [])
    unit_qty = strategy_unit_quantity(legs) or 0
    buy_premium = 0.0
    sell_premium = 0.0
    short_margin = 0.0
    for leg in legs:
        qty = leg_quantity(leg) or unit_qty or 1
        price = leg_entry_price(leg)
        premium = price * qty
        if leg_transaction(leg) == "BUY":
            buy_premium += premium
        else:
            sell_premium += premium
            short_margin += premium * max(1.0, float(short_option_margin_multiplier or 6.0))
    net_debit_total = buy_premium - sell_premium
    width = _vertical_width_value(legs)
    max_loss = 0.0
    method = "UNKNOWN"
    if unit_qty <= 0:
        required = 0.0
        method = "NO_QUANTITY"
    elif any(leg_transaction(l) == "BUY" for l in legs) and any(leg_transaction(l) == "SELL" for l in legs) and width > 0:
        if net_debit_total >= 0:
            # Debit vertical: maximum risk is the debit paid.
            required = net_debit_total
            max_loss = net_debit_total
            method = "DEFINED_RISK_DEBIT_SPREAD_NET_DEBIT"
        else:
            credit_total = abs(net_debit_total)
            required = max(0.0, width * unit_qty - credit_total)
            max_loss = required
            method = "DEFINED_RISK_CREDIT_SPREAD_MAX_LOSS"
    elif any(leg_transaction(l) == "SELL" for l in legs) and not any(leg_transaction(l) == "BUY" for l in legs):
        required = short_margin
        max_loss = short_margin
        method = "SHORT_OPTION_MARGIN_PROXY"
    elif net_debit_total >= 0:
        required = net_debit_total or buy_premium
        max_loss = required
        method = "LONG_PREMIUM_OR_NET_DEBIT"
    else:
        required = max(short_margin, abs(net_debit_total))
        max_loss = required
        method = "COMPLEX_SHORT_MARGIN_PROXY"
    return {
        "required_capital": round(max(0.0, required), 2),
        "max_loss_capital": round(max(0.0, max_loss), 2),
        "spread_qty": unit_qty,
        "leg_qty_total": sum(leg_quantity(l) for l in legs),
        "entry_spread_value": signed_net_price_per_unit(legs, "entry_price"),
        "buy_premium_capital": round(buy_premium, 2),
        "sell_premium_credit": round(sell_premium, 2),
        "short_margin_proxy": round(short_margin, 2),
        "vertical_width": round(width, 2),
        "capital_method": method,
    }

def managed_position_trade_entry(legs: Iterable[Any], strategy: str = "") -> Dict[str, Any]:
    legs = list(legs or [])
    capital = strategy_required_capital(legs, strategy=strategy)
    return {
        "entry_spread_value": signed_net_price_per_unit(legs, "entry_price"),
        "spread_qty": strategy_unit_quantity(legs),
        "leg_qty_total": sum(leg_quantity(l) for l in legs),
        "gross_abs_premium": gross_abs_premium(legs, "entry_price"),
        "required_capital": capital["required_capital"],
        "capital_method": capital["capital_method"],
    }
