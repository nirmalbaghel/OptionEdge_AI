from __future__ import annotations

from dataclasses import asdict, dataclass, field
from math import isfinite
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from optionedge_ai.contracts.enums import OptionType, TransactionType
from optionedge_ai.contracts.models import OptionChainSnapshot, OptionLeg, StrikeSelectionResult
from optionedge_ai.pricing import ExecutableSpreadPricingEngine, ExecutableSpreadPricingResult


def _num(value: Any, default: float = 0.0) -> float:
    try:
        v = float(value)
        return v if isfinite(v) else default
    except Exception:
        return default


@dataclass(frozen=True)
class StrikeCandidate:
    candidate_id: str
    strategy_name: str
    structure_label: str
    expiry: str
    legs: List[OptionLeg]
    executable_pricing: ExecutableSpreadPricingResult
    score: float
    approved: bool
    selected_reason: str = ""
    reject_reasons: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    metrics: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["legs"] = [ExecutableSpreadPricingResult._leg_dict(l) for l in self.legs]
        data["executable_pricing"] = self.executable_pricing.to_dict()
        return data


@dataclass(frozen=True)
class StrikeCombinationOptimizationResult:
    selected: Optional[StrikeCandidate]
    candidates: List[StrikeCandidate]
    rejected_candidates: List[Dict[str, Any]]
    status: str
    reason: str
    warnings: List[str] = field(default_factory=list)
    fallback_used: bool = False

    @property
    def approved(self) -> bool:
        return self.selected is not None and self.status == "APPROVED"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "status": self.status,
            "reason": self.reason,
            "selected": self.selected.to_dict() if self.selected else None,
            "candidates": [c.to_dict() for c in self.candidates],
            "rejected_candidates": list(self.rejected_candidates),
            "warnings": list(self.warnings),
            "fallback_used": self.fallback_used,
        }


class StrikeCombinationOptimizer:
    """Multi-strike/multi-width candidate optimizer for Phase 1C.

    It generates institutional alternatives for the selected strategy family and
    ranks them using Phase 1B executable fill-side pricing.  The optimizer never
    fabricates market rows; when a desired strike is unavailable it records an
    explicit rejection reason.
    """

    def __init__(self, settings: Any | None = None, executable_pricing: ExecutableSpreadPricingEngine | None = None) -> None:
        self.settings = settings
        self.executable_pricing = executable_pricing or ExecutableSpreadPricingEngine(settings)
        self.min_executable_rr = self._get_float("strike_optimizer.min_executable_rr", self._get_float("risk_reward.reject_below_rr", 1.0))
        self.min_score = self._get_float("strike_optimizer.min_score", 50.0)
        self.max_candidates = int(self._get_float("strike_optimizer.max_candidates", 24))

    def optimize(
        self,
        *,
        strategy_name: str,
        chain: OptionChainSnapshot,
        quantity: int,
        expected_move_points: Optional[float] = None,
        support: Optional[float] = None,
        resistance: Optional[float] = None,
        premium_risk_status: str = "UNKNOWN",
        theta_risk_status: str = "UNKNOWN",
        capital_available: Optional[float] = None,
    ) -> StrikeCombinationOptimizationResult:
        raw_candidates = self._generate(strategy_name, chain, int(quantity or 0), expected_move_points=expected_move_points, support=support, resistance=resistance)
        candidates: List[StrikeCandidate] = []
        rejected: List[Dict[str, Any]] = []
        warnings: List[str] = []
        if not raw_candidates:
            return StrikeCombinationOptimizationResult(None, [], [], "NO_CANDIDATES", f"No strike candidates could be generated for {strategy_name}", ["STRIKE_NOT_AVAILABLE"])
        for idx, (label, legs) in enumerate(raw_candidates[: self.max_candidates], start=1):
            cid = f"{strategy_name}:{label}:{idx}"
            pricing = self.executable_pricing.evaluate(
                strategy_name,
                legs,
                chain,
                capital_available=capital_available,
                premium_risk_status=premium_risk_status,
                theta_risk_status=theta_risk_status,
            )
            reject_reasons = self._candidate_reject_reasons(pricing, legs, chain, expected_move_points, capital_available, premium_risk_status, theta_risk_status)
            score = self._score(pricing, legs, chain, expected_move_points, premium_risk_status, theta_risk_status)
            approved = pricing.executable and score >= self.min_score and not reject_reasons
            reason = f"{label}; score={score:.1f}; exeRR={pricing.executable_rr}; fill={pricing.fill_quality_score}; width={pricing.spread_width}"
            cand = StrikeCandidate(
                candidate_id=cid,
                strategy_name=strategy_name,
                structure_label=label,
                expiry=str(chain.expiry),
                legs=list(legs),
                executable_pricing=pricing,
                score=round(score, 4),
                approved=approved,
                selected_reason=reason,
                reject_reasons=sorted(set(reject_reasons)),
                warnings=sorted(set(pricing.warnings)),
                metrics=self._metrics(pricing, legs, chain, expected_move_points),
            )
            candidates.append(cand)
            if not approved:
                rejected.append({"candidate_id": cid, "structure_label": label, "score": cand.score, "reject_reasons": cand.reject_reasons, "warnings": cand.warnings})
        approved_candidates = [c for c in candidates if c.approved]
        if not approved_candidates:
            return StrikeCombinationOptimizationResult(None, sorted(candidates, key=lambda c: c.score, reverse=True), rejected, "NO_STRIKE_COMBINATION_SAFE", "No executable strike/spread candidate passed institutional filters", warnings)
        selected = max(approved_candidates, key=lambda c: (c.score, c.executable_pricing.executable_rr or 0.0, c.executable_pricing.fill_quality_score))
        return StrikeCombinationOptimizationResult(selected, sorted(candidates, key=lambda c: c.score, reverse=True), [r for r in rejected if r.get("candidate_id") != selected.candidate_id], "APPROVED", selected.selected_reason, warnings)

    def to_strike_selection_result(self, result: StrikeCombinationOptimizationResult, *, liquidity_score: float, spread_score: float) -> Optional[StrikeSelectionResult]:
        if not result.selected:
            return None
        selected = result.selected
        rejected = [{"stage": "STRIKE_COMBINATION_OPTIMIZER", **r} for r in result.rejected_candidates]
        rejected.append({"stage": "STRIKE_COMBINATION_OPTIMIZER", "selected_candidate_id": selected.candidate_id, "selected_reason": selected.selected_reason})
        return StrikeSelectionResult(
            selected.strategy_name,
            selected.expiry,
            list(selected.executable_pricing.executable_legs or selected.legs),
            liquidity_score,
            spread_score,
            f"StrikeCombinationOptimizer selected {selected.structure_label}: {selected.selected_reason}",
            rejected,
        )

    def _generate(self, strategy_name: str, chain: OptionChainSnapshot, qty: int, *, expected_move_points: Optional[float], support: Optional[float], resistance: Optional[float]) -> List[Tuple[str, List[OptionLeg]]]:
        name = str(strategy_name or "").lower()
        strikes = self._strikes(chain)
        if not strikes or qty <= 0:
            return []
        atm = self._atm(chain, strikes)
        step = self._step(strikes)
        out: List[Tuple[str, List[OptionLeg]]] = []
        if name in {"bull_call_spread", "debit_spread_momentum", "oi_shift_breakout", "iv_expansion_breakout"}:
            out.extend(self._debit_call_candidates(chain, qty, atm, step, strikes, expected_move_points, resistance))
        elif name == "bear_put_spread":
            out.extend(self._debit_put_candidates(chain, qty, atm, step, strikes, expected_move_points, support))
        elif name == "bull_put_spread":
            out.extend(self._credit_put_candidates(chain, qty, atm, step, strikes))
        elif name == "bear_call_spread":
            out.extend(self._credit_call_candidates(chain, qty, atm, step, strikes))
        else:
            # Conservative generic fallback for unsupported structures: preserve
            # old behavior through the compatibility fallback rather than inventing
            # candidates for complex/non-directional structures.
            return []
        # Remove duplicate leg combinations while preserving labels.
        seen = set()
        unique: List[Tuple[str, List[OptionLeg]]] = []
        for label, legs in out:
            key = tuple((float(l.strike), l.option_type.value, l.transaction.value) for l in legs)
            if key not in seen:
                seen.add(key)
                unique.append((label, legs))
        return unique

    def _debit_call_candidates(self, chain: OptionChainSnapshot, qty: int, atm: float, step: float, strikes: List[float], expected_move_points: Optional[float], resistance: Optional[float]) -> List[Tuple[str, List[OptionLeg]]]:
        widths = self._widths(step, expected_move_points)
        candidates = []
        buy_points = [atm - step, atm, atm + step]
        for buy_raw in buy_points:
            buy = self._nearest(buy_raw, strikes)
            for width in widths:
                sell = self._nearest(buy + width, strikes)
                if sell > buy:
                    label = self._label(buy, sell, "CE_DEBIT")
                    candidates.append((label, [self._leg(chain, buy, OptionType.CE, TransactionType.BUY, qty), self._leg(chain, sell, OptionType.CE, TransactionType.SELL, qty)]))
        if resistance:
            buy = self._nearest(atm, strikes)
            sell = self._nearest(max(buy + step, resistance), strikes)
            if sell > buy:
                candidates.append(("TARGET_ZONE_SHORT_STRIKE_CE", [self._leg(chain, buy, OptionType.CE, TransactionType.BUY, qty), self._leg(chain, sell, OptionType.CE, TransactionType.SELL, qty)]))
        delta_buy = self._strike_by_delta(chain, OptionType.CE, 0.55, strikes)
        delta_sell = self._strike_by_delta(chain, OptionType.CE, 0.30, strikes)
        if delta_buy and delta_sell and delta_sell > delta_buy:
            candidates.append(("DELTA_BAND_CE_55_30", [self._leg(chain, delta_buy, OptionType.CE, TransactionType.BUY, qty), self._leg(chain, delta_sell, OptionType.CE, TransactionType.SELL, qty)]))
        return candidates

    def _debit_put_candidates(self, chain: OptionChainSnapshot, qty: int, atm: float, step: float, strikes: List[float], expected_move_points: Optional[float], support: Optional[float]) -> List[Tuple[str, List[OptionLeg]]]:
        widths = self._widths(step, expected_move_points)
        candidates = []
        buy_points = [atm + step, atm, atm - step]
        for buy_raw in buy_points:
            buy = self._nearest(buy_raw, strikes)
            for width in widths:
                sell = self._nearest(buy - width, strikes)
                if sell < buy:
                    label = self._label(buy, sell, "PE_DEBIT")
                    candidates.append((label, [self._leg(chain, buy, OptionType.PE, TransactionType.BUY, qty), self._leg(chain, sell, OptionType.PE, TransactionType.SELL, qty)]))
        if support:
            buy = self._nearest(atm, strikes)
            sell = self._nearest(min(buy - step, support), strikes)
            if sell < buy:
                candidates.append(("TARGET_ZONE_SHORT_STRIKE_PE", [self._leg(chain, buy, OptionType.PE, TransactionType.BUY, qty), self._leg(chain, sell, OptionType.PE, TransactionType.SELL, qty)]))
        delta_buy = self._strike_by_delta(chain, OptionType.PE, -0.55, strikes)
        delta_sell = self._strike_by_delta(chain, OptionType.PE, -0.30, strikes)
        if delta_buy and delta_sell and delta_sell < delta_buy:
            candidates.append(("DELTA_BAND_PE_55_30", [self._leg(chain, delta_buy, OptionType.PE, TransactionType.BUY, qty), self._leg(chain, delta_sell, OptionType.PE, TransactionType.SELL, qty)]))
        return candidates

    def _credit_put_candidates(self, chain: OptionChainSnapshot, qty: int, atm: float, step: float, strikes: List[float]) -> List[Tuple[str, List[OptionLeg]]]:
        candidates = []
        for sell_raw in [atm - step, atm - 2 * step, atm]:
            sell = self._nearest(sell_raw, strikes)
            hedge = self._nearest(sell - step, strikes)
            if hedge < sell:
                candidates.append((self._label(sell, hedge, "PE_CREDIT"), [self._leg(chain, sell, OptionType.PE, TransactionType.SELL, qty), self._leg(chain, hedge, OptionType.PE, TransactionType.BUY, qty)]))
        return candidates

    def _credit_call_candidates(self, chain: OptionChainSnapshot, qty: int, atm: float, step: float, strikes: List[float]) -> List[Tuple[str, List[OptionLeg]]]:
        candidates = []
        for sell_raw in [atm + step, atm + 2 * step, atm]:
            sell = self._nearest(sell_raw, strikes)
            hedge = self._nearest(sell + step, strikes)
            if hedge > sell:
                candidates.append((self._label(sell, hedge, "CE_CREDIT"), [self._leg(chain, sell, OptionType.CE, TransactionType.SELL, qty), self._leg(chain, hedge, OptionType.CE, TransactionType.BUY, qty)]))
        return candidates

    def _candidate_reject_reasons(self, pricing: ExecutableSpreadPricingResult, legs: List[OptionLeg], chain: OptionChainSnapshot, expected_move_points: Optional[float], capital_available: Optional[float], premium_risk_status: str, theta_risk_status: str) -> List[str]:
        reasons: List[str] = []
        for r in pricing.reject_reasons:
            txt = str(r).upper()
            if "ZERO_OR_MISSING_BID" in txt or "ZERO_BID" in txt:
                reasons.append("ZERO_BID")
                reasons.append("EXECUTABLE_PRICE_MISSING")
            elif "MISSING_ASK" in txt:
                reasons.append("MISSING_ASK")
                reasons.append("EXECUTABLE_PRICE_MISSING")
            elif "EXECUTABLE_PRICE_MISSING" in txt:
                reasons.append("EXECUTABLE_PRICE_MISSING")
            elif "WEAK_DEPTH" in txt:
                reasons.append("WEAK_DEPTH")
                reasons.append("LOW_OPTION_LIQUIDITY")
            elif "LOW_VOLUME" in txt or "LOW_OI" in txt or "LOW_OPTION_LIQUIDITY" in txt:
                reasons.append("LOW_OPTION_LIQUIDITY")
            elif "WIDE_BID_ASK" in txt or "BID_ASK_SPREAD_TOO_WIDE" in txt:
                reasons.append("WIDE_BID_ASK")
                reasons.append("BID_ASK_SPREAD_TOO_WIDE")
            else:
                reasons.append(str(r))
        for w in pricing.warnings:
            txt = str(w).upper()
            if "ZERO_OR_MISSING_BID" in txt:
                reasons.append("ZERO_BID")
                reasons.append("EXECUTABLE_PRICE_MISSING")
            elif "MISSING_ASK" in txt:
                reasons.append("MISSING_ASK")
                reasons.append("EXECUTABLE_PRICE_MISSING")
            if "WEAK_DEPTH" in txt:
                reasons.append("WEAK_DEPTH")
                reasons.append("LOW_OPTION_LIQUIDITY")
            elif "LOW_VOLUME" in txt or "LOW_OI" in txt:
                reasons.append("LOW_OPTION_LIQUIDITY")
            if "WIDE_BID_ASK" in txt:
                reasons.append("WIDE_BID_ASK")
                reasons.append("BID_ASK_SPREAD_TOO_WIDE")
        if pricing.executable_rr is None or pricing.executable_rr < self.min_executable_rr:
            reasons.append("RR_BELOW_THRESHOLD")
        if pricing.spread_width and expected_move_points and expected_move_points < pricing.spread_width * 0.35:
            reasons.append("EXPECTED_MOVE_NOT_ENOUGH")
        if capital_available is not None and pricing.executable_max_loss is not None and pricing.executable_max_loss > capital_available:
            reasons.append("CAPITAL_INSUFFICIENT")
        if str(premium_risk_status).upper() in {"HIGH", "EXTREME", "PREMIUM_TOO_EXPENSIVE"}:
            reasons.append("PREMIUM_TOO_EXPENSIVE")
        if str(theta_risk_status).upper() in {"HIGH", "EXTREME", "THETA_DECAY_TOO_HIGH"}:
            reasons.append("EXPIRY_DECAY_RISK_HIGH")
        if not pricing.executable:
            reasons.append("EXECUTABLE_PRICE_MISSING") if not reasons else None
        return sorted(set(reasons))

    def _score(self, pricing: ExecutableSpreadPricingResult, legs: List[OptionLeg], chain: OptionChainSnapshot, expected_move_points: Optional[float], premium_risk_status: str, theta_risk_status: str) -> float:
        rr_score = min(35.0, max(0.0, (pricing.executable_rr or 0.0) / max(self.min_executable_rr, 0.1) * 22.0))
        fill_score = min(25.0, max(0.0, pricing.fill_quality_score * 0.25))
        liq_score = min(15.0, max(0.0, _num(chain.liquidity_score, 50.0) * 0.15))
        width_score = 10.0
        if pricing.spread_width and expected_move_points:
            coverage = expected_move_points / max(pricing.spread_width, 1.0)
            width_score = min(15.0, max(0.0, coverage * 12.0))
        premium_score = 8.0 if str(premium_risk_status).upper() not in {"HIGH", "EXTREME", "PREMIUM_TOO_EXPENSIVE"} else 0.0
        theta_score = 7.0 if str(theta_risk_status).upper() not in {"HIGH", "EXTREME", "THETA_DECAY_TOO_HIGH"} else 0.0
        return max(0.0, min(100.0, rr_score + fill_score + liq_score + width_score + premium_score + theta_score))

    def _metrics(self, pricing: ExecutableSpreadPricingResult, legs: List[OptionLeg], chain: OptionChainSnapshot, expected_move_points: Optional[float]) -> Dict[str, Any]:
        return {
            "executable_rr": pricing.executable_rr,
            "midpoint_rr": pricing.midpoint_rr,
            "executable_max_loss": pricing.executable_max_loss,
            "executable_max_profit": pricing.executable_max_profit,
            "executable_breakeven": pricing.executable_breakeven,
            "spread_width": pricing.spread_width,
            "fill_quality_score": pricing.fill_quality_score,
            "expected_move_points": expected_move_points,
            "liquidity_score": chain.liquidity_score,
        }

    def _leg(self, chain: OptionChainSnapshot, strike: float, opt: OptionType, tx: TransactionType, qty: int) -> OptionLeg:
        price = self._mid_price(chain, strike, opt)
        delta = self._delta(chain, strike, opt)
        return OptionLeg(chain.instrument, str(chain.expiry), float(strike), opt, tx, int(qty), price, delta)

    def _strikes(self, chain: OptionChainSnapshot) -> List[float]:
        return sorted({_num(r.get("strike"), -1.0) for r in list(chain.strikes or []) if _num(r.get("strike"), -1.0) >= 0})

    def _atm(self, chain: OptionChainSnapshot, strikes: List[float]) -> float:
        return _num(chain.atm_strike, min(strikes, key=lambda x: abs(x - _num(chain.spot_price, 0.0))))

    def _step(self, strikes: List[float]) -> float:
        diffs = sorted({round(abs(strikes[i] - strikes[i - 1]), 4) for i in range(1, len(strikes)) if strikes[i] != strikes[i - 1]})
        return diffs[0] if diffs else 50.0

    def _widths(self, step: float, expected_move_points: Optional[float]) -> List[float]:
        widths = [step, step * 2, step * 3]
        if expected_move_points and expected_move_points > 0:
            widths.append(max(step, round(expected_move_points / step) * step))
        return sorted(set(w for w in widths if w > 0))

    def _nearest(self, desired: float, strikes: List[float]) -> float:
        return min(strikes, key=lambda x: abs(x - desired))

    def _row(self, chain: OptionChainSnapshot, strike: float) -> Dict[str, Any]:
        for row in chain.strikes or []:
            if abs(_num(row.get("strike"), -999999.0) - float(strike)) < 0.01:
                return row
        return {}

    def _mid_price(self, chain: OptionChainSnapshot, strike: float, opt: OptionType) -> Optional[float]:
        row = self._row(chain, strike)
        side = "ce" if opt == OptionType.CE else "pe"
        bid = _num(row.get(f"{side}_bid"), 0.0)
        ask = _num(row.get(f"{side}_ask"), 0.0)
        ltp = _num(row.get(f"{side}_ltp"), 0.0)
        if bid > 0 and ask > 0:
            return round((bid + ask) / 2.0, 4)
        return round(ltp, 4) if ltp > 0 else None

    def _delta(self, chain: OptionChainSnapshot, strike: float, opt: OptionType) -> Optional[float]:
        row = self._row(chain, strike)
        side = "ce" if opt == OptionType.CE else "pe"
        for key in (f"{side}_delta", "delta"):
            if key in row:
                val = _num(row.get(key), 0.0)
                if val:
                    return val
        return None

    def _strike_by_delta(self, chain: OptionChainSnapshot, opt: OptionType, target_delta: float, strikes: List[float]) -> Optional[float]:
        best = None
        for strike in strikes:
            d = self._delta(chain, strike, opt)
            if d is None:
                continue
            dist = abs(abs(d) - abs(target_delta))
            if best is None or dist < best[0]:
                best = (dist, strike)
        return best[1] if best else None

    def _label(self, a: float, b: float, prefix: str) -> str:
        return f"{prefix}_{int(a)}_{int(b)}"

    def _get_float(self, key: str, default: float) -> float:
        try:
            return float(self.settings.get(key, default)) if self.settings is not None else float(default)
        except Exception:
            return float(default)
