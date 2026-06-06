from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Dict, Iterable, List, Optional


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        if value in (None, "", "None", "null", "—"):
            return default
        return float(value)
    except Exception:
        return default


def _enum_value(value: Any) -> str:
    return str(getattr(value, "value", value) or "")


@dataclass(frozen=True)
class DecisionTruthGuardResult:
    approved: bool
    stage: str
    severity: str = "INFO"
    reasons: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    diagnostics: Dict[str, Any] = field(default_factory=dict)

    @property
    def primary_reason(self) -> str:
        return self.reasons[0] if self.reasons else (self.warnings[0] if self.warnings else "DECISION_TRUTH_APPROVED")

    def to_reasons(self) -> List[str]:
        if self.approved:
            return self.warnings or ["Decision truth guard approved"]
        return self.reasons or ["Decision truth guard rejected unsafe decision context"]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "approved": self.approved,
            "stage": self.stage,
            "severity": self.severity,
            "primary_reason": self.primary_reason,
            "reasons": list(self.reasons),
            "warnings": list(self.warnings),
            "diagnostics": dict(self.diagnostics),
        }


class DecisionTruthGuard:
    """Final hard gate for decision data truth before strategy approval/execution.

    This guard is intentionally conservative. It turns data/option-chain/fallback/
    premium-decay/protection ambiguity into explicit NO_TRADE/REJECT reasons so
    the decision engine does not hide system/data failure behind a generic market
    no-trade result. It is used in PAPER and LIVE because both modes must share
    the same decision truth; only order placement behavior differs later.
    """

    DEBIT_KEYWORDS = (
        "BULL_CALL", "BEAR_PUT", "DEBIT", "LONG_CALL", "LONG_PUT",
        "CALL_SPREAD", "PUT_SPREAD", "DIRECTIONAL_SPREAD",
    )

    def __init__(self, settings: Any = None) -> None:
        self.settings = settings

    def _get(self, key: str, default: Any = None) -> Any:
        getter = getattr(self.settings, "get", None)
        if callable(getter):
            try:
                return getter(key, default)
            except Exception:
                return default
        return default

    def evaluate_pre_strategy(
        self,
        *,
        bundle: Any,
        market: Any,
        chain: Any,
        data_ok: bool,
        data_reasons: List[str],
        volatility_report: Any = None,
        prediction: Optional[Dict[str, Any]] = None,
        mode: str = "PAPER",
    ) -> DecisionTruthGuardResult:
        reasons: List[str] = []
        warnings: List[str] = []
        diagnostics: Dict[str, Any] = {"mode": mode, "stage": "PRE_STRATEGY"}
        dq = getattr(bundle, "data_quality", None)
        rows = list(getattr(bundle, "option_rows", []) or [])
        meta = dict(getattr(market, "metadata", {}) or {})
        max_age = float(self._get("risk.stale_feed_seconds", 5.0) or 5.0)

        if not data_ok:
            reasons.extend(self._prefix("DATA_UNSAFE", data_reasons))
        if dq is not None:
            age = _safe_float(getattr(dq, "feed_age_seconds", None), 999999.0)
            diagnostics["feed_age_seconds"] = age
            diagnostics["data_quality_source"] = getattr(dq, "source", "UNKNOWN")
            if age > max_age:
                reasons.append(f"DATA_STALE: live feed age {age:.1f}s exceeds configured limit {max_age:.1f}s")
            for stale in list(getattr(dq, "stale_symbols", []) or [])[:20]:
                reasons.append(f"STALE_SYMBOL: {stale}")
            if not getattr(dq, "approved", False):
                reasons.extend(self._prefix("DATA_QUALITY_FATAL", getattr(dq, "fatal", []) or []))

        if not rows:
            reasons.append("OPTION_CHAIN_EMPTY: no broker-backed option-chain rows available")
        gate_approved = meta.get("option_chain_gate_approved")
        gate_reason = str(meta.get("option_chain_gate_reason") or "")
        gate_status = str(meta.get("option_chain_data_status") or "UNKNOWN")
        quote_truth_status = str(meta.get("quote_truth_status") or "UNKNOWN")
        selected_leg_truth_status = str(meta.get("selected_leg_truth_status") or "UNKNOWN")
        diagnostics["option_chain_gate_approved"] = gate_approved
        diagnostics["option_chain_data_status"] = gate_status
        diagnostics["quote_truth_status"] = quote_truth_status
        diagnostics["selected_leg_truth_status"] = selected_leg_truth_status
        entry_timing_truth = self._entry_timing_truth_payload(market, chain)
        if entry_timing_truth:
            diagnostics["entry_timing_truth"] = entry_timing_truth
            mtf_reasons, mtf_warnings = self._entry_timing_truth_pre_strategy_messages(entry_timing_truth)
            reasons.extend(mtf_reasons)
            warnings.extend(mtf_warnings)
        execution_block_statuses = {"NO_CHAIN_DATA", "LIVE_PARTIAL", "LIVE_PARTIAL_EXECUTION_BLOCKED", "LIVE_UNSAFE_FATAL"}
        if gate_approved is False or gate_status in execution_block_statuses:
            reasons.append(f"OPTION_CHAIN_TRUTH_BLOCK: status={gate_status}; {gate_reason or 'unified gate rejected chain'}")
        elif gate_status == "LIVE_DEGRADED_NON_EXECUTABLE":
            warnings.append(f"OPTION_CHAIN_DEGRADED_NON_BLOCKING: {gate_reason or 'non-selected rows degraded/excluded'}")

        execution_rows = self._execution_relevant_quote_rows(rows)
        fallback_hits = self._fallback_iv_hits(execution_rows)
        diagnostics["fallback_iv_hits"] = fallback_hits[:25]
        diagnostics["execution_relevant_quote_row_count"] = len(execution_rows)
        allow_fallback_iv = bool(self._get("quant_scenario.allow_config_fallback_iv", False))
        if fallback_hits and not allow_fallback_iv:
            reasons.append("FALLBACK_IV_BLOCK: config/default IV was used for live Greeks; execution requires broker-price solved/source IV")

        partial_rows = [r.get("strike") for r in rows if str(r.get("row_quality") or r.get("data_quality") or "").upper() != "LIVE_FULL"]
        non_blocking_excluded = [r.get("strike") for r in rows if bool(r.get("ce_quote_truth_excluded")) or bool(r.get("pe_quote_truth_excluded"))]
        blocking_quote_rows = [r.get("strike") for r in rows if bool(r.get("ce_quote_truth_trade_blocking")) or bool(r.get("pe_quote_truth_trade_blocking"))]
        diagnostics["partial_row_count"] = len(partial_rows)
        diagnostics["non_blocking_excluded_quote_row_count"] = len(non_blocking_excluded)
        diagnostics["blocking_quote_row_count"] = len(blocking_quote_rows)
        if blocking_quote_rows:
            reasons.append(f"OPTION_CHAIN_PARTIAL_ROWS: {len(blocking_quote_rows)} required strike rows are execution-blocking")
        elif partial_rows and gate_status != "LIVE_DEGRADED_NON_EXECUTABLE":
            reasons.append(f"OPTION_CHAIN_PARTIAL_ROWS: {len(partial_rows)} strike rows are not LIVE_FULL")
        elif partial_rows:
            warnings.append(f"OPTION_CHAIN_PARTIAL_ROWS_DEGRADED_NON_BLOCKING: {len(partial_rows)} non-critical rows are not LIVE_FULL")

        if volatility_report is not None:
            vdict = volatility_report.to_dict() if hasattr(volatility_report, "to_dict") else {}
            diagnostics["volatility_primary_reason"] = vdict.get("primary_reason")
            if not bool(getattr(volatility_report, "approved", True)):
                reasons.extend(self._prefix("VOLATILITY_UNSAFE", vdict.get("reasons") or [vdict.get("primary_reason") or "volatility report rejected"]))

        approved = not reasons
        return DecisionTruthGuardResult(approved, "PRE_STRATEGY_DECISION_TRUTH", "BLOCK" if reasons else ("WARN" if warnings else "INFO"), reasons, warnings, diagnostics)

    def evaluate_final_candidate(
        self,
        *,
        bundle: Any,
        market: Any,
        chain: Any,
        selected: Any,
        strike: Any,
        rr: Any,
        prediction: Optional[Dict[str, Any]] = None,
        mode: str = "PAPER",
    ) -> DecisionTruthGuardResult:
        prediction = prediction or {}
        reasons: List[str] = []
        warnings: List[str] = []
        rows = list(getattr(bundle, "option_rows", []) or [])
        diagnostics: Dict[str, Any] = {"mode": mode, "stage": "FINAL_CANDIDATE", "strategy": getattr(getattr(selected, "profile", None), "name", None)}
        max_age = float(self._get("risk.stale_feed_seconds", 5.0) or 5.0)

        selected_leg_issues = self._selected_leg_truth_issues(rows, strike, max_age=max_age)
        liquidity_issues = self._selected_leg_liquidity_reality_issues(rows, strike)
        diagnostics["selected_leg_issues"] = selected_leg_issues
        diagnostics["selected_leg_liquidity_issues"] = liquidity_issues
        if selected_leg_issues:
            reasons.extend(selected_leg_issues)
        if liquidity_issues:
            reasons.extend(liquidity_issues)

        rr_issues = self._rr_truth_issues(rr)
        diagnostics["rr_issues"] = rr_issues
        reasons.extend(rr_issues)

        premium_issues = self._option_premium_reality_issues(selected, strike, rr, prediction)
        market_structure_issues = self._market_structure_issues(market, prediction)
        mtf_issues = self._mtf_conflict_issues(market, prediction)
        diagnostics["option_premium_reality_issues"] = premium_issues
        diagnostics["market_structure_issues"] = market_structure_issues
        diagnostics["mtf_conflict_issues"] = mtf_issues
        reasons.extend(premium_issues)
        reasons.extend(market_structure_issues)
        reasons.extend(mtf_issues)

        expiry_block = self._same_day_expiry_block(selected=selected, strike=strike, rr=rr, prediction=prediction)
        diagnostics["same_day_expiry_guard"] = expiry_block
        if expiry_block.get("blocked"):
            reasons.append(expiry_block.get("reason") or "SAME_DAY_EXPIRY_PREMIUM_DECAY_BLOCK")
        elif expiry_block.get("warning"):
            warnings.append(expiry_block["warning"])

        chain_quality_issues = self._chain_quality_price_reality_issues(chain)
        diagnostics["chain_quality_issues"] = chain_quality_issues
        reasons.extend(chain_quality_issues)

        approved = not reasons
        return DecisionTruthGuardResult(approved, "FINAL_DECISION_TRUTH_HARD_GATE", "BLOCK" if reasons else ("WARN" if warnings else "INFO"), reasons, warnings, diagnostics)

    def _prefix(self, prefix: str, values: Iterable[Any]) -> List[str]:
        out = []
        for value in values or []:
            if value in (None, ""):
                continue
            s = str(value)
            out.append(s if s.startswith(prefix) else f"{prefix}: {s}")
        return out

    def _fallback_iv_hits(self, rows: List[Dict[str, Any]]) -> List[str]:
        hits: List[str] = []
        for row in rows:
            strike = row.get("strike", "UNKNOWN")
            for side in ("ce", "pe"):
                if str(row.get(f"{side}_iv_source") or "").upper() == "FALLBACK_CONFIG":
                    hits.append(f"{strike}:{side.upper()}")
        return hits

    def _execution_relevant_quote_rows(self, rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        relevant: List[Dict[str, Any]] = []
        non_excluded: List[Dict[str, Any]] = []
        for row in rows or []:
            side_relevance = {
                str(row.get("ce_quote_truth_relevance") or "").upper(),
                str(row.get("pe_quote_truth_relevance") or "").upper(),
            }
            side_excluded = bool(row.get("ce_quote_truth_excluded")) and bool(row.get("pe_quote_truth_excluded"))
            if not side_excluded:
                non_excluded.append(row)
            if side_relevance & {"ATM_CANDIDATE", "SELECTED", "REQUIRED"} and not side_excluded:
                relevant.append(row)
        return relevant or non_excluded or list(rows or [])

    def _entry_timing_truth_payload(self, market: Any, chain: Any = None) -> Dict[str, Any]:
        for source in (market, chain):
            try:
                meta = dict(getattr(source, "metadata", {}) or {})
            except Exception:
                meta = {}
            payload = meta.get("entry_timing_truth") or meta.get("mtf_availability_truth")
            if isinstance(payload, dict) and payload:
                return dict(payload)
        return {}

    def _entry_timing_truth_pre_strategy_messages(self, payload: Dict[str, Any]) -> tuple[List[str], List[str]]:
        reasons: List[str] = []
        warnings: List[str] = []
        status = str(payload.get("entry_timing_status") or "UNKNOWN").upper()
        impact = str(payload.get("trade_permission_impact") or "UNKNOWN").upper()
        missing = ",".join(str(x) for x in (payload.get("missing_timeframes") or []))
        skipped = ",".join(str(x) for x in (payload.get("skipped_timeframes") or []))
        require_all = bool(self._get("entry_timing.require_all_mtf", False))
        if impact == "BLOCK" or (require_all and status in {"UNAVAILABLE", "SKIPPED_HOT_PATH"}):
            reasons.append(
                f"MTF_CONFIRMATION_MISSING: entry_timing_status={status}; impact={impact}; missing={missing or 'NONE'}; skipped={skipped or 'NONE'}"
            )
        elif impact in {"WAIT", "REDUCE_CONFIDENCE"} or status in {"DEGRADED", "SKIPPED_HOT_PATH", "UNAVAILABLE"}:
            warnings.append(
                f"ENTRY_TIMING_DEGRADED: status={status}; impact={impact}; missing={missing or 'NONE'}; skipped={skipped or 'NONE'}"
            )
        return reasons, warnings

    def _selected_leg_truth_issues(self, rows: List[Dict[str, Any]], strike: Any, *, max_age: float) -> List[str]:
        issues: List[str] = []
        if strike is None:
            return ["STRIKE_SELECTION_MISSING: final candidate has no selected strike/legs"]
        by_key: Dict[tuple[float, str], Dict[str, Any]] = {}
        for row in rows:
            try:
                s = float(row.get("strike"))
            except Exception:
                continue
            by_key[(s, "CE")] = row
            by_key[(s, "PE")] = row
        for leg in list(getattr(strike, "legs", []) or []):
            side = _enum_value(getattr(leg, "option_type", "")).upper()
            key = (_safe_float(getattr(leg, "strike", 0.0)), side)
            row = by_key.get(key)
            label = getattr(leg, "symbol_hint", f"{key[0]}-{side}")
            if row is None:
                issues.append(f"SELECTED_LEG_NOT_IN_CHAIN: {label} is not present in unified option-chain truth")
                continue
            pfx = "ce" if side == "CE" else "pe"
            if _safe_float(row.get(f"{pfx}_bid"), 0.0) <= 0 or _safe_float(row.get(f"{pfx}_ask"), 0.0) <= 0:
                issues.append(f"SELECTED_LEG_DEPTH_MISSING: {label} has missing bid/ask depth")
            if _safe_float(row.get(f"{pfx}_oi"), 0.0) <= 0:
                issues.append(f"SELECTED_LEG_OI_MISSING: {label} has no broker OI")
            if str(row.get(f"{pfx}_iv_source") or "").upper() == "FALLBACK_CONFIG" and not bool(self._get("quant_scenario.allow_config_fallback_iv", False)):
                issues.append(f"SELECTED_LEG_FALLBACK_IV: {label} used config fallback IV")
            freshness = _safe_float(row.get(f"{pfx}_quote_freshness"), 999999.0)
            if freshness > max_age:
                issues.append(f"SELECTED_LEG_STALE_QUOTE: {label} age {freshness:.1f}s > {max_age:.1f}s")
        if not list(getattr(strike, "legs", []) or []):
            issues.append("SELECTED_LEGS_EMPTY: strike selection returned no legs")
        return issues

    def _rr_truth_issues(self, rr: Any) -> List[str]:
        if rr is None:
            return ["RR_MISSING: final candidate has no risk/reward result"]
        issues: List[str] = []
        max_loss = abs(_safe_float(getattr(rr, "max_loss", 0.0), 0.0))
        if _safe_float(getattr(rr, "rr_ratio", 0.0), 0.0) <= 0:
            issues.append("RR_INVALID: rr_ratio is zero/negative")
        if getattr(rr, "max_loss", None) in (None, "") or max_loss <= 0:
            issues.append("RR_INVALID_MAX_LOSS: max_loss missing/zero; risk cannot be approved")
        if not bool(getattr(rr, "approved", False)):
            issues.append(f"RR_NOT_APPROVED: {getattr(rr, 'reason', '') or 'risk/reward gate rejected'}")
        if bool(getattr(rr, "same_day_theta_dominance", False)):
            issues.append("SAME_DAY_THETA_DOMINANCE_BLOCK: RR scenario shows theta decay dominating expected move")
        if max_loss > 0:
            issues.extend(self._max_loss_budget_issues(max_loss, rr))
        return issues

    def _max_loss_budget_issues(self, max_loss: float, rr: Any) -> List[str]:
        issues: List[str] = []
        capital = _safe_float(
            self._get("capital.starting_capital", self._get("risk.simulated_capital", 0.0)),
            0.0,
        )
        risk_pct = _safe_float(
            self._get(
                "risk.max_trade_risk_pct",
                self._get(
                    "capital.small_capital.max_risk_per_trade_pct",
                    self._get("small_capital_growth_mode.risk_per_trade_pct", 1.0),
                ),
            ),
            1.0,
        )
        small_threshold = _safe_float(
            self._get("small_capital_growth_mode.small_capital_threshold", self._get("capital.small_capital_threshold", 75000.0)),
            75000.0,
        )
        small_mode = bool(self._get("capital.small_capital_mode", False)) or (capital > 0 and capital <= small_threshold)
        enforce_budget = bool(self._get("small_capital_growth_mode.no_trade_if_one_loss_can_damage_capital", True)) or small_mode
        if enforce_budget and capital > 0 and risk_pct > 0:
            allowed = capital * risk_pct / 100.0
            if max_loss > allowed:
                issues.append(
                    f"MAX_LOSS_RISK_BUDGET_BLOCK: max_loss {max_loss:.2f} > allowed {allowed:.2f} ({risk_pct:.2f}% of capital)"
                )
        max_prob = _safe_float(self._get("risk_reward.max_probability_max_loss", 0.28), 0.28)
        prob_max_loss = _safe_float(getattr(rr, "probability_of_max_loss", None), -1.0)
        if prob_max_loss < 0:
            scenario = getattr(rr, "scenario_report", {}) or {}
            if isinstance(scenario, dict):
                prob_max_loss = _safe_float(
                    scenario.get("probability_of_max_loss", scenario.get("probability_max_loss", -1.0)),
                    -1.0,
                )
        if max_prob >= 0 and prob_max_loss > max_prob:
            issues.append(
                f"MAX_LOSS_PROBABILITY_BLOCK: probability_of_max_loss {prob_max_loss:.2f} > allowed {max_prob:.2f}"
            )
        return issues

    def _same_day_expiry_block(self, *, selected: Any, strike: Any, rr: Any, prediction: Dict[str, Any]) -> Dict[str, Any]:
        expiry = getattr(strike, "expiry", None)
        for leg in list(getattr(strike, "legs", []) or []):
            expiry = expiry or getattr(leg, "expiry", None)
        days = self._days_to_expiry(expiry)
        name = str(getattr(getattr(selected, "profile", None), "name", "") or "").upper()
        family = str(_enum_value(getattr(getattr(selected, "profile", None), "family", ""))).upper()
        debit = any(k in name or k in family for k in self.DEBIT_KEYWORDS)
        decay = str(prediction.get("premium_decay_risk") or "UNKNOWN").upper()
        momentum = str(prediction.get("premium_momentum") or prediction.get("premium_momentum_state") or "UNKNOWN").upper()
        block_decay = bool(self._get("option_premium_risk.block_same_day_high_decay_debit_spreads", True))
        require_momentum = bool(self._get("option_premium_risk.require_premium_momentum_on_expiry", True))
        out = {"expiry": str(expiry or ""), "days_to_expiry": days if days is not None else "UNKNOWN", "debit_spread_like": debit, "premium_decay_risk": decay, "premium_momentum": momentum, "blocked": False}
        if days == 0 and debit and block_decay and decay in {"HIGH", "EXTREME"}:
            out.update({"blocked": True, "reason": "SAME_DAY_DEBIT_SPREAD_PREMIUM_DECAY_BLOCK: expiry-day debit spread blocked when premium decay risk is HIGH/EXTREME"})
        elif days == 0 and debit and require_momentum and momentum not in {"STRONG", "EXPANDING", "POSITIVE", "BULLISH", "BEARISH"}:
            out.update({"blocked": True, "reason": "SAME_DAY_DEBIT_SPREAD_MOMENTUM_BLOCK: expiry-day debit spread requires strong premium momentum"})
        return out

    def _chain_quality_price_reality_issues(self, chain: Any) -> List[str]:
        issues: List[str] = []
        min_liq = float(self._get("risk.min_liquidity_score", 50.0) or 50.0)
        min_spread = float(self._get("risk.min_spread_score", 45.0) or 45.0)
        liq = _safe_float(getattr(chain, "liquidity_score", 50.0), 50.0)
        spread = _safe_float(getattr(chain, "spread_score", 50.0), 50.0)
        if liq < min_liq:
            issues.append(f"CHAIN_LIQUIDITY_BLOCK: liquidity_score {liq:.1f} < required {min_liq:.1f}")
        if spread < min_spread:
            issues.append(f"CHAIN_SPREAD_BLOCK: spread_score {spread:.1f} < required {min_spread:.1f}")
        return issues


    def _selected_leg_liquidity_reality_issues(self, rows: List[Dict[str, Any]], strike: Any) -> List[str]:
        """Selected-leg executable-liquidity hard gate.

        LTP-only decisions are not acceptable for option spreads.  The final
        candidate must have real bid/ask, enough visible depth, non-zero volume,
        and an acceptable bid/ask spread for every selected leg.  This runs in
        PAPER and LIVE so paper decisions are not more optimistic than live fills.
        """
        issues: List[str] = []
        if strike is None:
            return issues
        max_spread_pct = float(self._get("decision_truth_hard_gate.max_selected_leg_bid_ask_spread_pct", self._get("smart_execution.max_bid_ask_spread_pct", 4.0)) or 4.0)
        min_bid_qty = int(float(self._get("decision_truth_hard_gate.min_selected_leg_bid_qty", 1) or 1))
        min_ask_qty = int(float(self._get("decision_truth_hard_gate.min_selected_leg_ask_qty", 1) or 1))
        min_volume = float(self._get("decision_truth_hard_gate.min_selected_leg_volume", 1.0) or 1.0)
        require_depth = bool(self._get("decision_truth_hard_gate.require_selected_leg_depth", True))
        by_key: Dict[tuple[float, str], Dict[str, Any]] = {}
        for row in rows:
            try:
                s = float(row.get("strike"))
            except Exception:
                continue
            by_key[(s, "CE")] = row
            by_key[(s, "PE")] = row
        for leg in list(getattr(strike, "legs", []) or []):
            side = _enum_value(getattr(leg, "option_type", "")).upper()
            row = by_key.get((_safe_float(getattr(leg, "strike", 0.0)), side))
            if row is None:
                continue
            pfx = "ce" if side == "CE" else "pe"
            label = getattr(leg, "symbol_hint", f"{getattr(leg, 'strike', '?')}-{side}")
            bid = _safe_float(row.get(f"{pfx}_bid"), 0.0)
            ask = _safe_float(row.get(f"{pfx}_ask"), 0.0)
            mid = (bid + ask) / 2.0 if bid > 0 and ask > 0 else 0.0
            spread_pct = ((ask - bid) / mid * 100.0) if mid > 0 else 999999.0
            bid_qty = int(_safe_float(row.get(f"{pfx}_bid_qty"), 0.0))
            ask_qty = int(_safe_float(row.get(f"{pfx}_ask_qty"), 0.0))
            volume = _safe_float(row.get(f"{pfx}_volume"), 0.0)
            if spread_pct > max_spread_pct:
                issues.append(f"SELECTED_LEG_WIDE_BID_ASK: {label} spread {spread_pct:.2f}% > {max_spread_pct:.2f}%")
            if require_depth and bid_qty < min_bid_qty:
                issues.append(f"SELECTED_LEG_BID_DEPTH_LOW: {label} bid_qty {bid_qty} < {min_bid_qty}")
            if require_depth and ask_qty < min_ask_qty:
                issues.append(f"SELECTED_LEG_ASK_DEPTH_LOW: {label} ask_qty {ask_qty} < {min_ask_qty}")
            if volume < min_volume:
                issues.append(f"SELECTED_LEG_VOLUME_LOW: {label} volume {volume:.0f} < {min_volume:.0f}")
        return issues

    def _option_premium_reality_issues(self, selected: Any, strike: Any, rr: Any, prediction: Dict[str, Any]) -> List[str]:
        issues: List[str] = []
        min_cost_adjusted_rr = float(self._get("decision_truth_hard_gate.min_cost_adjusted_rr", self._get("risk_reward.reject_below_rr", 1.0)) or 1.0)
        require_positive_ev = bool(self._get("decision_truth_hard_gate.require_positive_slippage_adjusted_ev", True))
        max_bid_ask_cost_pct_of_ev = float(self._get("decision_truth_hard_gate.max_bid_ask_cost_pct_of_ev", 65.0) or 65.0)
        cost_rr = _safe_float(getattr(rr, "cost_adjusted_rr", getattr(rr, "rr_ratio", 0.0)), 0.0)
        slip_ev = _safe_float(getattr(rr, "slippage_adjusted_ev", getattr(rr, "expected_value", 0.0)), 0.0)
        bid_ask_ev = abs(_safe_float(getattr(rr, "bid_ask_cost_adjusted_ev", 0.0), 0.0))
        base_ev = abs(_safe_float(getattr(rr, "expected_value", 0.0), 0.0))
        if cost_rr < min_cost_adjusted_rr:
            issues.append(f"OPTION_PREMIUM_COST_RR_BLOCK: cost_adjusted_rr {cost_rr:.2f} < {min_cost_adjusted_rr:.2f}")
        if require_positive_ev and slip_ev <= 0:
            issues.append(f"OPTION_PREMIUM_SLIPPAGE_EV_BLOCK: slippage_adjusted_ev {slip_ev:.2f} <= 0")
        if base_ev > 0 and bid_ask_ev > 0 and (bid_ask_ev / base_ev * 100.0) > max_bid_ask_cost_pct_of_ev:
            issues.append(f"OPTION_PREMIUM_BID_ASK_COST_BLOCK: bid/ask cost consumes {(bid_ask_ev/base_ev*100.0):.1f}% of EV")
        decay = str(prediction.get("premium_decay_risk") or "").upper()
        premium_state = str(prediction.get("premium_state") or prediction.get("option_premium_state") or "").upper()
        if decay in {"HIGH", "EXTREME"} and premium_state in {"EXPENSIVE", "OVERPRICED", "IV_RICH"}:
            issues.append("OPTION_PREMIUM_REALITY_BLOCK: premium is expensive while decay risk is HIGH/EXTREME")
        return issues

    def _market_structure_issues(self, market: Any, prediction: Dict[str, Any]) -> List[str]:
        """Hard-block abnormal market structures where normal strategies become unreliable."""
        issues: List[str] = []
        meta = dict(getattr(market, "metadata", {}) or {})
        merged = {**meta, **(prediction or {})}
        if bool(merged.get("high_impact_event_active") or merged.get("event_lock_active") or merged.get("news_event_lock")):
            issues.append("EVENT_SHOCK_BLOCK: high-impact event/news lock is active")
        vol_spike = _safe_float(merged.get("volatility_spike_score") or merged.get("sudden_candle_expansion_score"), 0.0)
        max_spike = float(self._get("decision_truth_hard_gate.max_volatility_spike_score", 85.0) or 85.0)
        if vol_spike >= max_spike:
            issues.append(f"VOLATILITY_SHOCK_BLOCK: spike score {vol_spike:.1f} >= {max_spike:.1f}")
        gap_type = str(merged.get("gap_type") or merged.get("opening_gap_type") or "").upper()
        opening_status = str(merged.get("opening_range_status") or "").upper()
        playbook = str(merged.get("active_playbook") or merged.get("gap_playbook") or "").upper()
        if gap_type in {"GAP_UP", "GAP_DOWN"} and opening_status in {"UNCONFIRMED", "FAILED_BREAKOUT", "BREAKING_AGAINST", "TRAP"}:
            issues.append(f"OPENING_RANGE_GAP_BLOCK: {gap_type} with unsafe opening range status {opening_status}")
        if playbook in {"NO_TRADE", "GAP_FADE_UNCONFIRMED", "TRAP_RISK"}:
            issues.append(f"OPENING_PLAYBOOK_BLOCK: active playbook is {playbook}")
        return issues

    def _mtf_conflict_issues(self, market: Any, prediction: Dict[str, Any]) -> List[str]:
        issues: List[str] = []
        meta = dict(getattr(market, "metadata", {}) or {})
        merged = {**meta, **(prediction or {})}
        entry_timing_truth = self._entry_timing_truth_payload(market)
        if entry_timing_truth:
            status = str(entry_timing_truth.get("entry_timing_status") or "UNKNOWN").upper()
            impact = str(entry_timing_truth.get("trade_permission_impact") or "UNKNOWN").upper()
            if impact == "BLOCK":
                missing = ",".join(str(x) for x in (entry_timing_truth.get("missing_timeframes") or []))
                issues.append(f"MTF_CONFIRMATION_MISSING: entry_timing_status={status}; missing={missing or 'NONE'}")
        conflict = bool(merged.get("mtf_conflict") or merged.get("mtf_alignment_break") or merged.get("lower_tf_conflict"))
        mtf_score = _safe_float(merged.get("mtf_alignment_score") or merged.get("mtf_score"), 100.0)
        min_mtf = float(self._get("decision_truth_hard_gate.min_mtf_alignment_score", 62.0) or 62.0)
        overextension = _safe_float(merged.get("overextension_score") or merged.get("chase_risk_score"), 0.0)
        max_over = float(self._get("decision_truth_hard_gate.max_overextension_score", 78.0) or 78.0)
        if conflict:
            issues.append("MTF_CONFLICT_BLOCK: higher/lower timeframe conflict or alignment break detected")
        if mtf_score < min_mtf:
            issues.append(f"MTF_ALIGNMENT_BLOCK: score {mtf_score:.1f} < {min_mtf:.1f}")
        if overextension >= max_over:
            issues.append(f"OVEREXTENSION_CHASE_BLOCK: overextension score {overextension:.1f} >= {max_over:.1f}")
        return issues

    def _days_to_expiry(self, expiry: Any) -> Optional[int]:
        if expiry in (None, "", "UNKNOWN"):
            return None
        try:
            return (datetime.fromisoformat(str(expiry)[:10]).date() - date.today()).days
        except Exception:
            return None
