from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any, Dict, Literal, Tuple


def safe_float(value: Any) -> float | None:
    try:
        if value in (None, "", "None", "null", "—"):
            return None
        return float(value)
    except Exception:
        return None


def safe_int(value: Any) -> int | None:
    try:
        if value in (None, "", "None", "null", "—"):
            return None
        return int(float(value))
    except Exception:
        return None


@dataclass(frozen=True)
class DepthLevel:
    price: float | None
    quantity: int | None
    orders: int | None = None

    @property
    def usable(self) -> bool:
        return bool(self.price is not None and self.price > 0 and self.quantity is not None and self.quantity > 0)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class DepthParseResult:
    """Executable bid/ask truth parsed from one broker quote.

    This parser intentionally never substitutes LTP for bid or ask. Missing
    depth remains missing so the data-truth gate can block execution with a
    precise row-level diagnostic instead of allowing optimistic paper/live
    execution assumptions.  It also preserves up to five raw depth levels per
    side so decision truth and replay can verify that best bid/ask came from
    actual broker depth, not from LTP or synthetic fields.
    """

    best_bid: float | None
    best_ask: float | None
    bid_qty: int | None
    ask_qty: int | None
    status: Literal["OK", "MISSING", "INVALID"]
    missing_reason: str | None
    raw_depth_buy_present: bool
    raw_depth_sell_present: bool
    executable_spread: float | None
    spread_pct: float | None
    buy_levels: Tuple[DepthLevel, ...] = ()
    sell_levels: Tuple[DepthLevel, ...] = ()

    @property
    def is_executable(self) -> bool:
        return self.status == "OK" and self.best_bid is not None and self.best_ask is not None

    def to_dict(self) -> Dict[str, Any]:
        out = asdict(self)
        out["buy_levels"] = [level.to_dict() for level in self.buy_levels]
        out["sell_levels"] = [level.to_dict() for level in self.sell_levels]
        return out


class QuoteDepthParser:
    """Shared quote-depth parser for snapshot, broker truth and reports."""

    @staticmethod
    def parse(quote: Dict[str, Any] | None) -> DepthParseResult:
        if not isinstance(quote, dict) or not quote:
            return DepthParseResult(
                best_bid=None,
                best_ask=None,
                bid_qty=None,
                ask_qty=None,
                status="MISSING",
                missing_reason="QUOTE_MISSING",
                raw_depth_buy_present=False,
                raw_depth_sell_present=False,
                executable_spread=None,
                spread_pct=None,
            )

        depth = quote.get("depth") or {}
        buy = depth.get("buy") or []
        sell = depth.get("sell") or []
        buy_levels = QuoteDepthParser._levels(buy)
        sell_levels = QuoteDepthParser._levels(sell)
        buy_present = bool(buy_levels)
        sell_present = bool(sell_levels)

        if not buy_present and not sell_present:
            return DepthParseResult(None, None, None, None, "MISSING", "DEPTH_BUY_SELL_EMPTY", False, False, None, None)
        if not buy_present:
            return DepthParseResult(None, None, None, None, "MISSING", "DEPTH_BUY_EMPTY", False, sell_present, None, None, buy_levels, sell_levels)
        if not sell_present:
            return DepthParseResult(None, None, None, None, "MISSING", "DEPTH_SELL_EMPTY", buy_present, False, None, None, buy_levels, sell_levels)

        best_buy = buy_levels[0]
        best_sell = sell_levels[0]
        bid = best_buy.price
        ask = best_sell.price
        bid_qty = best_buy.quantity
        ask_qty = best_sell.quantity

        if bid is None and ask is None:
            return DepthParseResult(bid, ask, bid_qty, ask_qty, "MISSING", "BEST_BID_AND_ASK_PRICE_MISSING", buy_present, sell_present, None, None, buy_levels, sell_levels)
        if bid is None:
            return DepthParseResult(bid, ask, bid_qty, ask_qty, "MISSING", "BEST_BID_PRICE_MISSING", buy_present, sell_present, None, None, buy_levels, sell_levels)
        if ask is None:
            return DepthParseResult(bid, ask, bid_qty, ask_qty, "MISSING", "BEST_ASK_PRICE_MISSING", buy_present, sell_present, None, None, buy_levels, sell_levels)
        if bid <= 0 and ask <= 0:
            return DepthParseResult(bid, ask, bid_qty, ask_qty, "MISSING", "BEST_BID_AND_ASK_NON_POSITIVE", buy_present, sell_present, None, None, buy_levels, sell_levels)
        if bid <= 0:
            return DepthParseResult(bid, ask, bid_qty, ask_qty, "MISSING", "BEST_BID_NON_POSITIVE", buy_present, sell_present, None, None, buy_levels, sell_levels)
        if ask <= 0:
            return DepthParseResult(bid, ask, bid_qty, ask_qty, "MISSING", "BEST_ASK_NON_POSITIVE", buy_present, sell_present, None, None, buy_levels, sell_levels)
        if ask < bid:
            return DepthParseResult(bid, ask, bid_qty, ask_qty, "INVALID", "BEST_ASK_BELOW_BID", buy_present, sell_present, round(ask - bid, 4), None, buy_levels, sell_levels)

        spread = round(ask - bid, 4)
        mid = (ask + bid) / 2.0
        spread_pct = round((spread / mid) * 100.0, 6) if mid > 0 else None
        return DepthParseResult(bid, ask, bid_qty, ask_qty, "OK", None, buy_present, sell_present, spread, spread_pct, buy_levels, sell_levels)

    @staticmethod
    def _levels(raw_levels: Any) -> Tuple[DepthLevel, ...]:
        levels = []
        for item in list(raw_levels or [])[:5]:
            if not isinstance(item, dict):
                continue
            levels.append(
                DepthLevel(
                    price=safe_float(item.get("price")),
                    quantity=safe_int(item.get("quantity")),
                    orders=safe_int(item.get("orders")),
                )
            )
        return tuple(levels)
