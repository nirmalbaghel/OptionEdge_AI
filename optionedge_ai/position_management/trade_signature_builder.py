from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional
import hashlib
import json


OPEN_POSITION_STATUSES = {
    "PLANNED", "APPROVED", "ORDER_SENT", "PARTIALLY_FILLED", "OPEN",
    "PARTIAL_EXITED", "PARTIALLY_CLOSED", "BREAKEVEN_ACTIVE", "TRAILING_ACTIVE", "CLOSING",
}
CLOSED_POSITION_STATUSES = {"CLOSED", "CANCELLED", "REJECTED", "FAILED", "ERROR", "NO_EXECUTION"}


@dataclass(frozen=True)
class TradeSignatureDetails:
    """Deterministic identity for one options trade idea/position.

    The exact signature is used to prevent duplicate entries into the same
    contract structure. The exposure signature is broader and catches repeated
    same-direction exposure in the same instrument even if strikes shift by one
    step on every scan.
    """

    trade_signature: str
    exposure_signature: str
    instrument: str
    strategy: str
    mode: str
    direction: str
    strategy_family: str
    expiries: List[str] = field(default_factory=list)
    legs: List[Dict[str, Any]] = field(default_factory=list)
    strike_set: List[str] = field(default_factory=list)
    option_types: List[str] = field(default_factory=list)
    tradingsymbols: List[str] = field(default_factory=list)
    fingerprint: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "trade_signature": self.trade_signature,
            "exposure_signature": self.exposure_signature,
            "instrument": self.instrument,
            "strategy": self.strategy,
            "mode": self.mode,
            "direction": self.direction,
            "strategy_family": self.strategy_family,
            "expiries": self.expiries,
            "legs": self.legs,
            "strike_set": self.strike_set,
            "option_types": self.option_types,
            "tradingsymbols": self.tradingsymbols,
            "fingerprint": self.fingerprint,
        }


class TradeSignatureBuilder:
    """Builds stable signatures from ExecutionPlan, TradeLogRecord or ManagedPosition.

    This module is intentionally dependency-light so it can be used by PAPER,
    SHADOW, RESTRICTED_LIVE and LIVE code paths without importing broker/executor
    internals.
    """

    def build_from_plan(self, plan: Any) -> TradeSignatureDetails:
        return self._build(
            instrument=getattr(plan, "instrument", ""),
            strategy=getattr(plan, "strategy_name", ""),
            mode=self._enum_value(getattr(plan, "mode", "")),
            legs=getattr(plan, "legs", []) or [],
        )

    def build_from_trade(self, trade: Any) -> TradeSignatureDetails:
        return self._build(
            instrument=getattr(trade, "instrument", ""),
            strategy=getattr(trade, "strategy", ""),
            mode=self._enum_value(getattr(trade, "mode", "")),
            legs=getattr(trade, "legs", []) or [],
        )

    def build_from_position(self, position: Any) -> TradeSignatureDetails:
        meta = getattr(position, "metadata", {}) or {}
        saved = getattr(position, "trade_signature", None) or meta.get("trade_signature")
        exposure = getattr(position, "exposure_signature", None) or meta.get("exposure_signature")
        details = self._build(
            instrument=getattr(position, "instrument", ""),
            strategy=getattr(position, "strategy", ""),
            mode=getattr(position, "mode", ""),
            legs=getattr(position, "legs", []) or [],
        )
        if saved or exposure:
            return TradeSignatureDetails(
                trade_signature=str(saved or details.trade_signature),
                exposure_signature=str(exposure or details.exposure_signature),
                instrument=details.instrument,
                strategy=details.strategy,
                mode=details.mode,
                direction=getattr(position, "direction", None) or meta.get("direction") or details.direction,
                strategy_family=getattr(position, "strategy_family", None) or meta.get("strategy_family") or details.strategy_family,
                expiries=details.expiries,
                legs=details.legs,
                strike_set=details.strike_set,
                option_types=details.option_types,
                tradingsymbols=details.tradingsymbols,
                fingerprint=details.fingerprint,
            )
        return details

    def _build(self, instrument: Any, strategy: Any, mode: Any, legs: Iterable[Any]) -> TradeSignatureDetails:
        instrument_s = str(instrument or "UNKNOWN").upper()
        strategy_s = str(strategy or "UNKNOWN").lower()
        mode_s = str(mode or "UNKNOWN").upper()
        normalized_legs = [self._leg_dict(l) for l in legs]
        normalized_legs.sort(key=lambda x: (
            x.get("expiry", ""),
            float(x.get("strike") or 0.0),
            x.get("option_type", ""),
            x.get("transaction", ""),
            x.get("tradingsymbol", ""),
        ))
        direction = self._infer_direction(strategy_s, normalized_legs)
        family = self._strategy_family(strategy_s)
        expiries = sorted({str(l.get("expiry", "")) for l in normalized_legs if l.get("expiry")})
        strike_set = [f"{int(float(l.get('strike') or 0)) if float(l.get('strike') or 0).is_integer() else l.get('strike')}{l.get('option_type','')}" for l in normalized_legs]
        option_types = sorted({str(l.get("option_type", "")) for l in normalized_legs if l.get("option_type")})
        tradingsymbols = [str(l.get("tradingsymbol")) for l in normalized_legs if l.get("tradingsymbol")]
        leg_key = ";".join(
            f"{l.get('transaction','')}:{l.get('expiry','')}:{self._strike_key(l.get('strike'))}:{l.get('option_type','')}:{l.get('tradingsymbol','')}"
            for l in normalized_legs
        )
        trade_signature = "|".join([instrument_s, strategy_s, mode_s, leg_key or "NO_LEGS"])
        exposure_signature = "|".join([instrument_s, family, direction, mode_s])
        fp = hashlib.sha256(trade_signature.encode("utf-8")).hexdigest()[:16]
        return TradeSignatureDetails(
            trade_signature=trade_signature,
            exposure_signature=exposure_signature,
            instrument=instrument_s,
            strategy=strategy_s,
            mode=mode_s,
            direction=direction,
            strategy_family=family,
            expiries=expiries,
            legs=normalized_legs,
            strike_set=strike_set,
            option_types=option_types,
            tradingsymbols=tradingsymbols,
            fingerprint=fp,
        )

    def _leg_dict(self, leg: Any) -> Dict[str, Any]:
        data = {}
        for name in ("instrument", "expiry", "strike", "option_type", "transaction", "quantity", "price", "tradingsymbol", "exchange", "instrument_token", "lot_size"):
            data[name] = self._enum_value(getattr(leg, name, None))
        # PositionLegState uses entry_price and open_quantity.
        if data.get("price") in (None, ""):
            data["price"] = getattr(leg, "entry_price", None)
        if data.get("quantity") in (None, ""):
            data["quantity"] = getattr(leg, "open_quantity", getattr(leg, "quantity", None))
        try:
            data["strike"] = float(data.get("strike") or 0.0)
        except Exception:
            data["strike"] = 0.0
        data["transaction"] = str(data.get("transaction") or "").upper()
        data["option_type"] = str(data.get("option_type") or "").upper()
        data["instrument"] = str(data.get("instrument") or "").upper()
        return data

    def _infer_direction(self, strategy: str, legs: List[Dict[str, Any]]) -> str:
        s = strategy.lower()
        if any(k in s for k in ("bear", "short_momentum", "breakdown")):
            return "BEARISH"
        if any(k in s for k in ("bull", "long_momentum", "breakout")):
            return "BULLISH"
        if any(k in s for k in ("condor", "straddle", "strangle", "calendar", "vrp", "theta", "range")):
            return "RANGE"
        score = 0
        for leg in legs:
            tx = str(leg.get("transaction", "")).upper()
            opt = str(leg.get("option_type", "")).upper()
            sign = 1 if tx == "BUY" else -1
            if opt == "CE":
                score += sign
            elif opt == "PE":
                score -= sign
        if score > 0:
            return "BULLISH"
        if score < 0:
            return "BEARISH"
        return "NEUTRAL"

    def _strategy_family(self, strategy: str) -> str:
        s = strategy.lower()
        if "arbitrage" in s:
            return "ARBITRAGE"
        if any(k in s for k in ("spread", "momentum", "breakout", "bear_", "bull_")):
            return "DIRECTIONAL"
        if any(k in s for k in ("condor", "straddle", "strangle", "vrp", "theta")):
            return "VOLATILITY"
        if any(k in s for k in ("ratio", "backspread", "calendar")):
            return "COMPLEX"
        return "UNKNOWN"

    def _enum_value(self, value: Any) -> Any:
        if value is None:
            return ""
        if hasattr(value, "value"):
            return value.value
        return value

    def _strike_key(self, value: Any) -> str:
        try:
            f = float(value or 0.0)
            return str(int(f)) if f.is_integer() else str(f)
        except Exception:
            return str(value or "0")

    def to_json(self, details: TradeSignatureDetails) -> str:
        return json.dumps(details.to_dict(), sort_keys=True, default=str)
