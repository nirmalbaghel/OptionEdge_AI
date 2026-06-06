from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Tuple

from optionedge_ai.contracts.enums import OptionType, TransactionType
from optionedge_ai.contracts.models import OptionChainSnapshot, OptionLeg, StrikeSelectionResult
from optionedge_ai.costs.charges import IndianOptionsChargesModel


@dataclass(frozen=True)
class ExecutableLegPrice:
    instrument: str
    expiry: str
    strike: float
    option_type: str
    transaction: str
    quantity: int
    bid: Optional[float] = None
    ask: Optional[float] = None
    bid_qty: Optional[float] = None
    ask_qty: Optional[float] = None
    ltp: Optional[float] = None
    volume: Optional[float] = None
    oi: Optional[float] = None
    midpoint: Optional[float] = None
    entry_price: Optional[float] = None
    exit_price: Optional[float] = None
    price_source: str = "MISSING"
    quote_source: str = "SIDE_SPECIFIC"
    bid_ask_width_abs: Optional[float] = None
    bid_ask_width_pct: Optional[float] = None
    slippage_per_unit: float = 0.0
    impact_per_unit: float = 0.0
    depth_sufficient: bool = False
    executable: bool = False
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ExecutableSpreadPricingResult:
    strategy_name: str
    pricing_mode: str
    spread_type: str
    executable: bool
    original_legs: List[OptionLeg]
    executable_legs: List[OptionLeg]
    leg_prices: List[ExecutableLegPrice]
    entry_debit: Optional[float] = None
    entry_credit: Optional[float] = None
    exit_liquidation_value: Optional[float] = None
    close_cost: Optional[float] = None
    spread_width: Optional[float] = None
    charges: float = 0.0
    slippage_total: float = 0.0
    impact_total: float = 0.0
    executable_max_loss: Optional[float] = None
    executable_max_profit: Optional[float] = None
    executable_breakeven: Optional[float] = None
    executable_rr: Optional[float] = None
    midpoint_entry_value: Optional[float] = None
    midpoint_rr: Optional[float] = None
    fill_quality_score: float = 0.0
    rr_label: str = "REWARD_RISK"
    approval_checks: Dict[str, Any] = field(default_factory=dict)
    leg_details: List[Dict[str, Any]] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    reject_reasons: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["original_legs"] = [self._leg_dict(l) for l in self.original_legs]
        data["executable_legs"] = [self._leg_dict(l) for l in self.executable_legs]
        return data

    @staticmethod
    def _leg_dict(leg: OptionLeg) -> Dict[str, Any]:
        return {
            "instrument": leg.instrument,
            "expiry": leg.expiry,
            "strike": leg.strike,
            "option_type": leg.option_type.value if hasattr(leg.option_type, "value") else str(leg.option_type),
            "transaction": leg.transaction.value if hasattr(leg.transaction, "value") else str(leg.transaction),
            "quantity": leg.quantity,
            "price": leg.price,
            "tradingsymbol": leg.tradingsymbol,
            "exchange": leg.exchange,
            "instrument_token": leg.instrument_token,
            "lot_size": leg.lot_size,
        }


class ExecutableSpreadPricingEngine:
    """Institutional fill-side pricing for OptionEdge_AI option structures.

    Phase 1B replaces optimistic midpoint/LTP proof inputs with executable
    buy-ask/sell-bid prices before RR/EV evaluation.  It does not optimize
    expiry or strike selection; it prices the structure already selected by
    existing engines and marks the structure unsafe when executable quotes are
    unavailable or too poor.
    """

    def __init__(self, settings: Any | None = None, charges_model: IndianOptionsChargesModel | None = None) -> None:
        self.settings = settings
        self.charges_model = charges_model or IndianOptionsChargesModel()
        self.default_slippage_pct = float(self._get("executable_pricing.slippage_pct", self._get("risk_reward.slippage_pct", 0.15)) or 0.0)
        self.impact_depth_multiplier = float(self._get("executable_pricing.impact_depth_multiplier", 1.0) or 1.0)
        self.max_bid_ask_pct = float(self._get("executable_pricing.max_bid_ask_spread_pct", self._get("risk.max_option_bid_ask_spread_pct", 12.0)) or 12.0)
        self.min_depth_ratio = float(self._get("executable_pricing.min_depth_ratio", 1.0) or 1.0)
        self.min_fill_quality_score = float(self._get("executable_pricing.min_fill_quality_score", 55.0) or 55.0)
        self.min_leg_volume = float(self._get("executable_pricing.min_leg_volume", self._get("risk.min_option_volume", 0.0)) or 0.0)
        self.min_leg_oi = float(self._get("executable_pricing.min_leg_oi", self._get("risk.min_option_oi", 0.0)) or 0.0)
        self.min_executable_rr = float(self._get("executable_pricing.min_rr", self._get("risk_reward.reject_below_rr", 1.2)) or 1.2)
        self.max_premium_per_trade = float(self._get("executable_pricing.max_premium_per_trade", self._get("small_capital.max_premium_per_trade", 0.0)) or 0.0)
        self.max_premium_capital_pct = float(self._get("executable_pricing.max_premium_capital_pct", 18.0) or 18.0)
        self.block_same_day_expiry = bool(self._get("executable_pricing.block_same_day_expiry", self._get("small_capital.block_same_day_expiry", True)))

    def price_strike_selection(
        self,
        strike: StrikeSelectionResult,
        chain: OptionChainSnapshot,
        *,
        capital_available: Optional[float] = None,
        premium_risk_status: str = "UNKNOWN",
        theta_risk_status: str = "UNKNOWN",
    ) -> Tuple[StrikeSelectionResult, ExecutableSpreadPricingResult]:
        result = self.evaluate(
            strike.strategy_name,
            list(strike.legs or []),
            chain,
            capital_available=capital_available,
            premium_risk_status=premium_risk_status,
            theta_risk_status=theta_risk_status,
        )
        priced = StrikeSelectionResult(
            strike.strategy_name,
            strike.expiry,
            result.executable_legs,
            strike.liquidity_score,
            strike.spread_cost_score,
            self._append_reason(strike.reason, result),
            list(strike.rejected_strikes or []) + self._result_rejections(result),
        )
        return priced, result

    def evaluate(
        self,
        strategy_name: str,
        legs: List[OptionLeg],
        chain: OptionChainSnapshot,
        *,
        capital_available: Optional[float] = None,
        premium_risk_status: str = "UNKNOWN",
        theta_risk_status: str = "UNKNOWN",
    ) -> ExecutableSpreadPricingResult:
        if not legs:
            return ExecutableSpreadPricingResult(strategy_name, "EXECUTABLE_BID_ASK", "EMPTY", False, [], [], [], warnings=["NO_LEGS"], reject_reasons=["NO_LEGS"])
        leg_prices = [self.price_leg(leg, chain) for leg in legs]
        executable_legs = [self._with_price(leg, lp.entry_price) for leg, lp in zip(legs, leg_prices)]
        warnings: List[str] = []
        reject_reasons: List[str] = []
        for lp in leg_prices:
            warnings.extend(lp.warnings)
            if not lp.executable:
                reject_reasons.append(f"LEG_NOT_EXECUTABLE:{lp.option_type}:{lp.strike}:{lp.transaction}")
        reject_reasons.extend(self._structure_rejections(legs, chain))
        spread_type = self._classify_spread(legs)
        spread_width = self._spread_width(legs)
        charges = float(self.charges_model.estimate_entry_exit(executable_legs).total)
        slippage_total = round(sum(abs(lp.slippage_per_unit) * max(1, lp.quantity) for lp in leg_prices), 4)
        impact_total = round(sum(abs(lp.impact_per_unit) * max(1, lp.quantity) for lp in leg_prices), 4)
        midpoint_entry_value = self._midpoint_entry_value(leg_prices)
        entry_debit = entry_credit = exit_liquidation_value = close_cost = None
        max_loss = max_profit = breakeven = executable_rr = midpoint_rr = None
        if spread_type in {"DEBIT_SPREAD", "LONG_SINGLE", "MIXED_DEBIT"}:
            debit = self._entry_debit(leg_prices)
            entry_debit = max(0.0, debit) if debit is not None else None
            exit_liquidation_value = self._exit_liquidation_value(leg_prices)
            if entry_debit is not None:
                if spread_width and spread_width > 0 and len(legs) >= 2:
                    max_loss = max(0.0, entry_debit * self._qty_factor(legs) + charges)
                    max_profit = max(0.0, spread_width * self._qty_factor(legs) - entry_debit * self._qty_factor(legs) - charges)
                    breakeven = self._debit_breakeven(legs, entry_debit)
                    executable_rr = self._safe_ratio(max_profit, max_loss)
                    if midpoint_entry_value is not None:
                        mid_loss = max(0.0, abs(midpoint_entry_value) * self._qty_factor(legs) + charges)
                        mid_profit = max(0.0, spread_width * self._qty_factor(legs) - abs(midpoint_entry_value) * self._qty_factor(legs) - charges)
                        midpoint_rr = self._safe_ratio(mid_profit, mid_loss)
                else:
                    max_loss = max(0.0, entry_debit * self._qty_factor(legs) + charges)
        elif spread_type in {"CREDIT_SPREAD", "SHORT_SINGLE", "MIXED_CREDIT"}:
            credit = self._entry_credit(leg_prices)
            entry_credit = max(0.0, credit) if credit is not None else None
            close_cost = self._close_cost(leg_prices)
            if entry_credit is not None:
                if spread_width and spread_width > 0 and len(legs) >= 2:
                    max_profit = max(0.0, entry_credit * self._qty_factor(legs) - charges)
                    max_loss = max(0.0, spread_width * self._qty_factor(legs) - entry_credit * self._qty_factor(legs) + charges)
                    breakeven = self._credit_breakeven(legs, entry_credit)
                    executable_rr = self._safe_ratio(max_profit, max_loss)
                    if midpoint_entry_value is not None:
                        mid_credit = max(0.0, midpoint_entry_value)
                        mid_profit = max(0.0, mid_credit * self._qty_factor(legs) - charges)
                        mid_loss = max(0.0, spread_width * self._qty_factor(legs) - mid_credit * self._qty_factor(legs) + charges)
                        midpoint_rr = self._safe_ratio(mid_profit, mid_loss)
                else:
                    max_profit = max(0.0, entry_credit * self._qty_factor(legs) - charges)
        else:
            warnings.append("COMPLEX_STRUCTURE_PRICED_LEG_BY_LEG_ONLY")
        fill_quality = self._fill_quality(leg_prices)
        if fill_quality < self.min_fill_quality_score:
            warnings.append(f"FILL_QUALITY_BELOW_MIN:{fill_quality:.1f}<{self.min_fill_quality_score:.1f}")
            reject_reasons.append("FILL_QUALITY_BELOW_MIN")
        reject_reasons.extend(self._canonical_quote_rejections(leg_prices, warnings))
        approval_checks = self._approval_checks(
            strategy_name=strategy_name,
            legs=legs,
            chain=chain,
            spread_type=spread_type,
            entry_debit=entry_debit,
            entry_credit=entry_credit,
            max_loss=max_loss,
            max_profit=max_profit,
            executable_rr=executable_rr,
            capital_available=capital_available,
            premium_risk_status=premium_risk_status,
            theta_risk_status=theta_risk_status,
        )
        reject_reasons.extend(list(approval_checks.get("reject_reasons", []) or []))
        warnings.extend(list(approval_checks.get("warnings", []) or []))
        executable = bool(leg_prices) and all(lp.executable for lp in leg_prices) and not reject_reasons
        if not executable:
            warnings.append("EXECUTABLE_BID_ASK_PRICING_UNSAFE")
        return ExecutableSpreadPricingResult(
            strategy_name=strategy_name,
            pricing_mode="EXECUTABLE_BID_ASK",
            spread_type=spread_type,
            executable=executable,
            original_legs=legs,
            executable_legs=executable_legs,
            leg_prices=leg_prices,
            entry_debit=self._round(entry_debit),
            entry_credit=self._round(entry_credit),
            exit_liquidation_value=self._round(exit_liquidation_value),
            close_cost=self._round(close_cost),
            spread_width=self._round(spread_width),
            charges=self._round(charges) or 0.0,
            slippage_total=self._round(slippage_total) or 0.0,
            impact_total=self._round(impact_total) or 0.0,
            executable_max_loss=self._round(max_loss),
            executable_max_profit=self._round(max_profit),
            executable_breakeven=self._round(breakeven),
            executable_rr=self._round(executable_rr),
            midpoint_entry_value=self._round(midpoint_entry_value),
            midpoint_rr=self._round(midpoint_rr),
            fill_quality_score=self._round(fill_quality) or 0.0,
            rr_label="REWARD_RISK_FROM_EXECUTABLE_FILL_SIDE",
            approval_checks=approval_checks,
            leg_details=self._leg_details(legs, leg_prices),
            warnings=sorted(set(warnings)),
            reject_reasons=sorted(set(reject_reasons)),
        )

    def price_leg(self, leg: OptionLeg, chain: OptionChainSnapshot) -> ExecutableLegPrice:
        row = self._row(chain, leg.strike)
        side = "ce" if leg.option_type == OptionType.CE else "pe"
        bid = self._num(self._first(row, f"{side}_bid", "bid", "best_bid", "bid_price"))
        ask = self._num(self._first(row, f"{side}_ask", "ask", "best_ask", "ask_price"))
        bid_qty = self._num(self._first(row, f"{side}_bid_qty", "bid_qty", "buy_quantity", "depth_bid_qty"))
        ask_qty = self._num(self._first(row, f"{side}_ask_qty", "ask_qty", "sell_quantity", "depth_ask_qty"))
        ltp = self._num(self._first(row, f"{side}_ltp", "ltp", "last_price"))
        volume = self._num(self._first(row, f"{side}_volume", f"{side}_traded_volume", "volume", "traded_volume"))
        oi = self._num(self._first(row, f"{side}_oi", "oi", "open_interest"))
        warnings: List[str] = []
        midpoint = None
        width_abs = width_pct = None
        executable_quote = bid is not None and ask is not None and bid > 0 and ask > 0 and ask >= bid
        if bid is None or bid <= 0:
            warnings.append("ZERO_OR_MISSING_BID")
        if ask is None or ask <= 0:
            warnings.append("MISSING_ASK")
        if bid is not None and ask is not None and ask < bid:
            warnings.append("ASK_BELOW_BID_INVALID_QUOTE")
            executable_quote = False
        if executable_quote:
            midpoint = (bid + ask) / 2.0
            width_abs = ask - bid
            width_pct = (width_abs / midpoint) * 100.0 if midpoint > 0 else None
            if width_pct is not None and width_pct > self.max_bid_ask_pct:
                warnings.append(f"WIDE_BID_ASK_SPREAD:{width_pct:.2f}%>{self.max_bid_ask_pct:.2f}%")
            required_depth = max(1, int(abs(leg.quantity or 0))) * self.min_depth_ratio
            available_depth = ask_qty if leg.transaction == TransactionType.BUY else bid_qty
            if available_depth is None or available_depth < required_depth:
                warnings.append(f"WEAK_DEPTH:{available_depth or 0:.0f}<{required_depth:.0f}")
            if self.min_leg_volume > 0 and (volume is None or volume < self.min_leg_volume):
                warnings.append(f"LOW_VOLUME:{volume or 0:.0f}<{self.min_leg_volume:.0f}")
            if self.min_leg_oi > 0 and (oi is None or oi < self.min_leg_oi):
                warnings.append(f"LOW_OI:{oi or 0:.0f}<{self.min_leg_oi:.0f}")
        slippage_per_unit = 0.0
        impact_per_unit = 0.0
        entry = exit_px = None
        if executable_quote:
            entry_side = ask if leg.transaction == TransactionType.BUY else bid
            exit_side = bid if leg.transaction == TransactionType.BUY else ask
            slippage_per_unit = float(entry_side or 0.0) * (self.default_slippage_pct / 100.0)
            depth = ask_qty if leg.transaction == TransactionType.BUY else bid_qty
            qty = max(1, abs(int(leg.quantity or 0)))
            if depth and depth > 0 and qty > depth * self.impact_depth_multiplier and width_abs:
                impact_per_unit = max(0.0, (qty / max(depth, 1.0) - self.impact_depth_multiplier) * width_abs * 0.25)
            if leg.transaction == TransactionType.BUY:
                entry = float(ask or 0.0) + slippage_per_unit + impact_per_unit
                exit_px = max(0.0, float(bid or 0.0) - slippage_per_unit - impact_per_unit)
            else:
                entry = max(0.0, float(bid or 0.0) - slippage_per_unit - impact_per_unit)
                exit_px = float(ask or 0.0) + slippage_per_unit + impact_per_unit
        executable = executable_quote and not any(w.startswith("WIDE_BID_ASK_SPREAD") or w.startswith("WEAK_DEPTH") or w.startswith("LOW_VOLUME") or w.startswith("LOW_OI") for w in warnings)
        source = "EXECUTABLE_BID_ASK" if executable_quote else ("LTP_FALLBACK_PROOF_ONLY" if ltp and ltp > 0 else "MISSING")
        quote_source = "SIDE_SPECIFIC" if any(k in row for k in (f"{side}_bid", f"{side}_ask")) else "GENERIC_SAFE_MAPPED" if row else "NO_ROW"
        return ExecutableLegPrice(
            instrument=leg.instrument,
            expiry=str(leg.expiry),
            strike=float(leg.strike),
            option_type=leg.option_type.value if hasattr(leg.option_type, "value") else str(leg.option_type),
            transaction=leg.transaction.value if hasattr(leg.transaction, "value") else str(leg.transaction),
            quantity=int(leg.quantity or 0),
            bid=bid,
            ask=ask,
            bid_qty=bid_qty,
            ask_qty=ask_qty,
            ltp=ltp,
            volume=volume,
            oi=oi,
            midpoint=self._round(midpoint),
            entry_price=self._round(entry),
            exit_price=self._round(exit_px),
            price_source=source,
            quote_source=quote_source,
            bid_ask_width_abs=self._round(width_abs),
            bid_ask_width_pct=self._round(width_pct),
            slippage_per_unit=self._round(slippage_per_unit) or 0.0,
            impact_per_unit=self._round(impact_per_unit) or 0.0,
            depth_sufficient=not any(w.startswith("WEAK_DEPTH") for w in warnings),
            executable=executable,
            warnings=warnings,
        )


    def _structure_rejections(self, legs: List[OptionLeg], chain: OptionChainSnapshot) -> List[str]:
        reasons: List[str] = []
        if not legs:
            return ["NO_LEGS"]
        keys = set()
        expiries = set()
        for leg in legs:
            opt = leg.option_type.value if hasattr(leg.option_type, "value") else str(leg.option_type)
            tx = leg.transaction.value if hasattr(leg.transaction, "value") else str(leg.transaction)
            if opt not in {"CE", "PE"}:
                reasons.append("INVALID_OPTION_TYPE")
            if tx not in {"BUY", "SELL"}:
                reasons.append("INVALID_TRANSACTION_SIDE")
            if float(getattr(leg, "strike", 0.0) or 0.0) <= 0:
                reasons.append("INVALID_STRIKE")
            expiry = str(getattr(leg, "expiry", "") or "")[:10]
            if not expiry:
                reasons.append("EXPIRY_SELECTION_MISSING")
            expiries.add(expiry)
            qty = int(getattr(leg, "quantity", 0) or 0)
            lot = int(getattr(leg, "lot_size", 0) or 0)
            if lot > 0 and qty % lot != 0:
                reasons.append("LOT_SIZE_INVALID")
            keys.add((expiry, float(getattr(leg, "strike", 0.0) or 0.0), opt, tx))
        if len(keys) != len(legs):
            reasons.append("DUPLICATE_SPREAD_LEGS")
        if len({(str(getattr(leg, "expiry", "") or "")[:10]) for leg in legs}) > 1:
            # Calendar/diagonal may intentionally use multiple expiries, but this engine is pricing
            # a single chain snapshot. Reject unless the snapshot explicitly declares multi-expiry support.
            if not bool((getattr(chain, "metadata", {}) or {}).get("multi_expiry_pricing_supported")):
                reasons.append("EXPIRY_SELECTION_MISMATCH")
        chain_expiry = str(getattr(chain, "expiry", "") or "")[:10]
        if chain_expiry:
            for leg in legs:
                if str(getattr(leg, "expiry", "") or "")[:10] != chain_expiry and not bool((getattr(chain, "metadata", {}) or {}).get("multi_expiry_pricing_supported")):
                    reasons.append("EXPIRY_SELECTION_MISMATCH")
                    break
        return sorted(set(reasons))

    def _approval_checks(
        self,
        *,
        strategy_name: str,
        legs: List[OptionLeg],
        chain: OptionChainSnapshot,
        spread_type: str,
        entry_debit: Optional[float],
        entry_credit: Optional[float],
        max_loss: Optional[float],
        max_profit: Optional[float],
        executable_rr: Optional[float],
        capital_available: Optional[float],
        premium_risk_status: str,
        theta_risk_status: str,
    ) -> Dict[str, Any]:
        reject: List[str] = []
        warnings: List[str] = []
        qty_factor = self._qty_factor(legs)
        total_debit = float(entry_debit or 0.0) * max(1, qty_factor)
        total_credit = float(entry_credit or 0.0) * max(1, qty_factor)
        if spread_type in {"DEBIT_SPREAD", "LONG_SINGLE", "MIXED_DEBIT"} and entry_debit is None:
            reject.append("EXECUTABLE_PRICE_MISSING")
        if spread_type in {"CREDIT_SPREAD", "SHORT_SINGLE", "MIXED_CREDIT"} and entry_credit is None:
            reject.append("EXECUTABLE_PRICE_MISSING")
        if spread_type in {"DEBIT_SPREAD", "LONG_SINGLE", "MIXED_DEBIT"} and total_debit <= 0:
            reject.append("PREMIUM_TOO_EXPENSIVE" if str(premium_risk_status).upper() in {"HIGH", "EXTREME", "PREMIUM_TOO_EXPENSIVE"} else "EXECUTABLE_PRICE_MISSING")
        if spread_type in {"CREDIT_SPREAD", "SHORT_SINGLE", "MIXED_CREDIT"} and total_credit < 0:
            reject.append("DEBIT_CREDIT_INCONSISTENT")
        if executable_rr is None:
            reject.append("RR_BELOW_THRESHOLD")
        elif executable_rr < self.min_executable_rr:
            reject.append("RR_BELOW_THRESHOLD")
        if max_profit is not None and max_loss is not None and max_profit <= 0 and max_loss <= 0:
            reject.append("POP_EV_UNRELIABLE")
        if str(premium_risk_status).upper() in {"HIGH", "EXTREME", "PREMIUM_TOO_EXPENSIVE"}:
            reject.append("PREMIUM_TOO_EXPENSIVE")
        if str(theta_risk_status).upper() in {"HIGH", "EXTREME", "THETA_DECAY_TOO_HIGH"}:
            reject.append("EXPIRY_DECAY_RISK_HIGH")
        if self._is_same_day_expiry(legs or [], chain) and self.block_same_day_expiry:
            reject.append("SAME_DAY_EXPIRY_BLOCKED")
        if self.max_premium_per_trade > 0 and total_debit > self.max_premium_per_trade:
            reject.append("PREMIUM_TOO_EXPENSIVE")
        if capital_available is not None:
            cap = float(capital_available or 0.0)
            if max_loss is not None and float(max_loss) > cap:
                reject.append("CAPITAL_INSUFFICIENT")
            if self.max_premium_capital_pct > 0 and total_debit > 0 and cap > 0 and (total_debit / cap) * 100.0 > self.max_premium_capital_pct:
                reject.append("PREMIUM_TOO_EXPENSIVE")
        return {
            "strategy_name": strategy_name,
            "spread_type": spread_type,
            "debit_credit_consistent": "DEBIT_CREDIT_INCONSISTENT" not in reject,
            "premium_affordable": "PREMIUM_TOO_EXPENSIVE" not in reject,
            "rr_ok": "RR_BELOW_THRESHOLD" not in reject,
            "capital_ok": "CAPITAL_INSUFFICIENT" not in reject,
            "same_day_expiry_blocked": "SAME_DAY_EXPIRY_BLOCKED" in reject,
            "total_entry_debit": self._round(total_debit),
            "total_entry_credit": self._round(total_credit),
            "capital_available": self._round(capital_available),
            "min_required_rr": self.min_executable_rr,
            "reject_reasons": sorted(set(reject)),
            "warnings": sorted(set(warnings)),
        }

    def _leg_details(self, legs: List[OptionLeg], leg_prices: List[ExecutableLegPrice]) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        for leg, lp in zip(legs, leg_prices):
            rows.append({
                "buy_sell": lp.transaction,
                "transaction": lp.transaction,
                "tradingsymbol": getattr(leg, "tradingsymbol", None),
                "instrument": lp.instrument,
                "strike": lp.strike,
                "option_type": lp.option_type,
                "expiry": lp.expiry,
                "bid": lp.bid,
                "ask": lp.ask,
                "ltp": lp.ltp,
                "volume": lp.volume,
                "oi": lp.oi,
                "executable_price": lp.entry_price,
                "quantity": lp.quantity,
                "lot_size": getattr(leg, "lot_size", None),
                "bid_qty": lp.bid_qty,
                "ask_qty": lp.ask_qty,
                "bid_ask_width_pct": lp.bid_ask_width_pct,
                "price_source": lp.price_source,
                "executable": lp.executable,
                "rejection_reasons": list(lp.warnings or []),
            })
        return rows

    def _is_same_day_expiry(self, legs: List[OptionLeg], chain: OptionChainSnapshot) -> bool:
        from datetime import date, datetime
        expiry = None
        for leg in legs:
            exp = str(getattr(leg, "expiry", "") or "")[:10]
            if exp:
                expiry = exp
                break
        if not expiry:
            expiry = str(getattr(chain, "expiry", "") or "")[:10]
        try:
            return datetime.fromisoformat(expiry).date() == date.today()
        except Exception:
            return False


    def _canonical_quote_rejections(self, leg_prices: List[ExecutableLegPrice], warnings: List[str]) -> List[str]:
        out: List[str] = []
        text = " | ".join(list(warnings or []) + [w for lp in leg_prices for w in (lp.warnings or [])]).upper()
        if "ZERO_OR_MISSING_BID" in text or "MISSING_ASK" in text or "ASK_BELOW_BID" in text:
            out.append("EXECUTABLE_PRICE_MISSING")
        if "WIDE_BID_ASK_SPREAD" in text:
            out.append("BID_ASK_SPREAD_TOO_WIDE")
        if "WEAK_DEPTH" in text or "LOW_VOLUME" in text or "LOW_OI" in text:
            out.append("LOW_OPTION_LIQUIDITY")
        return sorted(set(out))

    def _append_reason(self, existing: str, result: ExecutableSpreadPricingResult) -> str:
        suffix = f"ExecutablePricing={result.pricing_mode}; executable={result.executable}; type={result.spread_type}; exeRR={result.executable_rr}; fillQuality={result.fill_quality_score}"
        return (existing + " | " + suffix).strip(" |") if existing else suffix

    def _result_rejections(self, result: ExecutableSpreadPricingResult) -> List[Dict[str, Any]]:
        out = []
        for reason in result.reject_reasons:
            out.append({"stage": "EXECUTABLE_SPREAD_PRICING", "reason": reason})
        for warning in result.warnings:
            out.append({"stage": "EXECUTABLE_SPREAD_PRICING", "warning": warning})
        return out

    def _classify_spread(self, legs: List[OptionLeg]) -> str:
        if len(legs) == 1:
            return "LONG_SINGLE" if legs[0].transaction == TransactionType.BUY else "SHORT_SINGLE"
        buys = [l for l in legs if l.transaction == TransactionType.BUY]
        sells = [l for l in legs if l.transaction == TransactionType.SELL]
        if len(legs) == 2 and len(buys) == 1 and len(sells) == 1:
            buy = buys[0]
            sell = sells[0]
            if buy.option_type == sell.option_type:
                # Directional debit spreads usually buy the nearer strike and sell farther OTM.
                if buy.option_type == OptionType.CE:
                    return "DEBIT_SPREAD" if buy.strike < sell.strike else "CREDIT_SPREAD"
                if buy.option_type == OptionType.PE:
                    return "DEBIT_SPREAD" if buy.strike > sell.strike else "CREDIT_SPREAD"
            entry_sign = sum((1 if l.transaction == TransactionType.SELL else -1) * float(l.price or 0.0) for l in legs)
            return "MIXED_CREDIT" if entry_sign > 0 else "MIXED_DEBIT"
        # Multi-leg structures are still priced leg-by-leg; credit/debit determined by executable cashflow.
        legacy_cash = sum((1 if l.transaction == TransactionType.SELL else -1) * float(l.price or 0.0) for l in legs)
        return "MIXED_CREDIT" if legacy_cash > 0 else "MIXED_DEBIT"

    def _entry_debit(self, leg_prices: List[ExecutableLegPrice]) -> Optional[float]:
        cash = self._entry_cashflow(leg_prices)
        return abs(cash) if cash is not None and cash < 0 else 0.0 if cash == 0 else None

    def _entry_credit(self, leg_prices: List[ExecutableLegPrice]) -> Optional[float]:
        cash = self._entry_cashflow(leg_prices)
        return cash if cash is not None and cash > 0 else 0.0 if cash == 0 else None

    def _entry_cashflow(self, leg_prices: List[ExecutableLegPrice]) -> Optional[float]:
        cash = 0.0
        for lp in leg_prices:
            if lp.entry_price is None:
                return None
            sign = 1.0 if lp.transaction == "SELL" else -1.0
            cash += sign * float(lp.entry_price)
        return cash

    def _exit_liquidation_value(self, leg_prices: List[ExecutableLegPrice]) -> Optional[float]:
        value = 0.0
        for lp in leg_prices:
            if lp.exit_price is None:
                return None
            sign = 1.0 if lp.transaction == "BUY" else -1.0
            value += sign * float(lp.exit_price)
        return value

    def _close_cost(self, leg_prices: List[ExecutableLegPrice]) -> Optional[float]:
        value = self._exit_liquidation_value(leg_prices)
        return abs(value) if value is not None and value < 0 else value

    def _midpoint_entry_value(self, leg_prices: List[ExecutableLegPrice]) -> Optional[float]:
        cash = 0.0
        for lp in leg_prices:
            if lp.midpoint is None:
                return None
            sign = 1.0 if lp.transaction == "SELL" else -1.0
            cash += sign * float(lp.midpoint)
        return abs(cash) if cash < 0 else cash

    def _spread_width(self, legs: List[OptionLeg]) -> Optional[float]:
        if len(legs) < 2:
            return None
        try:
            same_type = len({l.option_type for l in legs}) == 1
            if not same_type:
                return max(float(l.strike) for l in legs) - min(float(l.strike) for l in legs)
            return abs(float(legs[0].strike) - float(legs[1].strike))
        except Exception:
            return None

    def _debit_breakeven(self, legs: List[OptionLeg], debit: float) -> Optional[float]:
        buys = [l for l in legs if l.transaction == TransactionType.BUY]
        if not buys:
            return None
        buy = buys[0]
        return float(buy.strike) + debit if buy.option_type == OptionType.CE else float(buy.strike) - debit

    def _credit_breakeven(self, legs: List[OptionLeg], credit: float) -> Optional[float]:
        sells = [l for l in legs if l.transaction == TransactionType.SELL]
        if not sells:
            return None
        sell = sells[0]
        return float(sell.strike) - credit if sell.option_type == OptionType.CE else float(sell.strike) + credit

    def _qty_factor(self, legs: List[OptionLeg]) -> int:
        qtys = [abs(int(l.quantity or 0)) for l in legs if int(l.quantity or 0) != 0]
        return min(qtys) if qtys else 1

    def _fill_quality(self, leg_prices: List[ExecutableLegPrice]) -> float:
        if not leg_prices:
            return 0.0
        scores = []
        for lp in leg_prices:
            score = 100.0
            if not lp.executable:
                score -= 45.0
            if lp.bid_ask_width_pct is not None:
                score -= min(40.0, max(0.0, lp.bid_ask_width_pct - 2.0) * 2.0)
            if not lp.depth_sufficient:
                score -= 20.0
            if lp.impact_per_unit > 0:
                score -= min(15.0, lp.impact_per_unit * 2.0)
            scores.append(max(0.0, score))
        return sum(scores) / len(scores)

    def _with_price(self, leg: OptionLeg, price: Optional[float]) -> OptionLeg:
        return OptionLeg(
            leg.instrument, leg.expiry, leg.strike, leg.option_type, leg.transaction, leg.quantity,
            price if price is not None else leg.price, leg.delta, leg.gamma, leg.theta, leg.vega,
            leg.tradingsymbol, leg.exchange, leg.instrument_token, leg.lot_size,
        )

    def _row(self, chain: OptionChainSnapshot, strike: Any) -> Dict[str, Any]:
        for row in list(getattr(chain, "strikes", []) or []):
            try:
                if abs(float(row.get("strike", -1)) - float(strike)) < 0.01:
                    return row
            except Exception:
                continue
        return {}

    def _first(self, row: Dict[str, Any], *keys: str) -> Any:
        for k in keys:
            if k in row and row.get(k) not in (None, ""):
                return row.get(k)
        return None

    def _num(self, value: Any) -> Optional[float]:
        try:
            if value in (None, ""):
                return None
            return float(value)
        except Exception:
            return None

    def _safe_ratio(self, numerator: Optional[float], denominator: Optional[float]) -> Optional[float]:
        if numerator is None or denominator is None or denominator <= 0:
            return None
        return numerator / denominator

    def _round(self, value: Optional[float]) -> Optional[float]:
        if value is None:
            return None
        try:
            return round(float(value), 4)
        except Exception:
            return None

    def _get(self, key: str, default: Any = None) -> Any:
        try:
            return self.settings.get(key, default) if self.settings is not None else default
        except Exception:
            return default
