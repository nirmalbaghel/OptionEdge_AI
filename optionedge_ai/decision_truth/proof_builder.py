from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional

from optionedge_ai.contracts.enums import DecisionStatus, OptionType, TransactionType
from optionedge_ai.contracts.models import OptionChainSnapshot, OptionLeg, RiskRewardResult, StrikeSelectionResult, StrategyDecision

from .models import BacktestModeProof, LegPriceSourceProof, RRInputProof, SpreadValueProof, StrategyDecisionTruth, DecisionLatencySummary


def _as_value(v: Any) -> str:
    return v.value if hasattr(v, "value") else str(v)


def _float_or_none(v: Any) -> Optional[float]:
    try:
        if v in (None, "", "None", "null"):
            return None
        return float(v)
    except Exception:
        return None


def _safe_pct(numerator: Optional[float], denominator: Optional[float]) -> Optional[float]:
    if numerator is None or denominator is None or denominator <= 0:
        return None
    return round((numerator / denominator) * 100.0, 4)


class DecisionTruthProofBuilder:
    """Builds proof-only decision truth records without changing behavior."""

    def build_leg_price_proofs(self, strike: StrikeSelectionResult | None, chain: OptionChainSnapshot | None) -> List[LegPriceSourceProof]:
        if strike is None:
            return []
        return [self._leg_price_proof(leg, chain) for leg in list(getattr(strike, "legs", []) or [])]

    def _leg_price_proof(self, leg: OptionLeg, chain: OptionChainSnapshot | None) -> LegPriceSourceProof:
        side = "ce" if leg.option_type == OptionType.CE else "pe"
        row = self._row(chain, getattr(leg, "strike", None)) if chain is not None else {}
        bid = self._first_float(row, f"{side}_bid", "bid", "best_bid", "bid_price")
        ask = self._first_float(row, f"{side}_ask", "ask", "best_ask", "ask_price")
        bid_qty = self._first_float(row, f"{side}_bid_qty", "bid_qty", "best_bid_qty")
        ask_qty = self._first_float(row, f"{side}_ask_qty", "ask_qty", "best_ask_qty")
        ltp = self._first_float(row, f"{side}_ltp", "ltp", "last_price", "last_traded_price")
        reference_price = _float_or_none(getattr(leg, "price", None))
        spread_abs: Optional[float] = None
        spread_pct: Optional[float] = None
        executable = False
        midpoint_available = False
        warnings: List[str] = []
        if bid is not None and ask is not None and bid > 0 and ask > 0 and ask >= bid:
            executable = True
            midpoint_available = True
            spread_abs = round(ask - bid, 4)
            mid = (ask + bid) / 2.0
            spread_pct = _safe_pct(spread_abs, mid)
        elif bid is not None and ask is not None and ask < bid:
            warnings.append("ASK_BELOW_BID_INVALID_QUOTE")
        if reference_price is None or reference_price <= 0:
            source = "MISSING"
        elif executable and abs(reference_price - ((bid + ask) / 2.0)) <= max(0.01, reference_price * 0.001):
            source = "MIDPOINT"
        elif ltp is not None and ltp > 0 and abs(reference_price - ltp) <= max(0.01, ltp * 0.001):
            source = "LTP"
        elif executable and (
            (leg.transaction == TransactionType.BUY and abs(reference_price - ask) <= max(0.01, ask * 0.001))
            or (leg.transaction == TransactionType.SELL and abs(reference_price - bid) <= max(0.01, bid * 0.001))
        ):
            source = "BID_ASK"
        else:
            source = "LAST_KNOWN" if reference_price and (not executable and not ltp) else "UNKNOWN"
        if not executable:
            warnings.append("EXECUTABLE_BID_ASK_NOT_AVAILABLE")
        if source in {"MIDPOINT", "LTP", "LAST_KNOWN", "UNKNOWN"}:
            warnings.append(f"LEG_REFERENCE_PRICE_SOURCE_{source}")
        return LegPriceSourceProof(
            instrument=getattr(leg, "instrument", ""),
            expiry=str(getattr(leg, "expiry", "")),
            strike=float(getattr(leg, "strike", 0.0) or 0.0),
            option_type=_as_value(getattr(leg, "option_type", "")),
            transaction=_as_value(getattr(leg, "transaction", "")),
            quantity=int(getattr(leg, "quantity", 0) or 0),
            price_source=source,
            reference_price=reference_price,
            bid=bid,
            ask=ask,
            bid_qty=bid_qty,
            ask_qty=ask_qty,
            ltp=ltp,
            spread_width_abs=spread_abs,
            spread_width_pct=spread_pct,
            executable_bid_ask_available=executable,
            midpoint_price_available=midpoint_available,
            warnings=warnings,
        )

    def build_rr_input_proof(self, rr: RiskRewardResult | None, leg_proofs: List[LegPriceSourceProof]) -> RRInputProof:
        if rr is None:
            return RRInputProof(input_source="UNKNOWN", reason="RR/EV was not evaluated for this decision")
        sources = {p.price_source for p in leg_proofs if p.price_source}
        executable_all = bool(leg_proofs) and all(p.executable_bid_ask_available for p in leg_proofs)
        if getattr(rr, "scenario_report", None) and str((rr.scenario_report or {}).get("backtest_mode") or "").upper().endswith("PROXY"):
            source = "PROXY"
        elif "BID_ASK" in sources and executable_all:
            source = "EXECUTABLE_BID_ASK"
        elif "MIDPOINT" in sources:
            source = "MIDPOINT"
        elif "LTP" in sources:
            source = "LTP"
        else:
            source = "UNKNOWN"
        warnings: List[str] = []
        if source != "EXECUTABLE_BID_ASK":
            warnings.append(f"RR_INPUT_NOT_PROVEN_EXECUTABLE: {source}")
        return RRInputProof(
            input_source=source,
            executable_rr_available=(source == "EXECUTABLE_BID_ASK"),
            rr_ratio=_float_or_none(getattr(rr, "rr_ratio", None)),
            expected_value=_float_or_none(getattr(rr, "expected_value", None)),
            probability_of_profit=_float_or_none(getattr(rr, "probability_of_profit", None)),
            cost_adjusted_rr=_float_or_none(getattr(rr, "cost_adjusted_rr", None)),
            bid_ask_cost_adjusted_ev=_float_or_none(getattr(rr, "bid_ask_cost_adjusted_ev", None)),
            slippage_adjusted_ev=_float_or_none(getattr(rr, "slippage_adjusted_ev", None)),
            reason=str(getattr(rr, "reason", "") or ""),
            warnings=warnings,
        )

    def build_spread_value_proof(self, position_or_signal: Any = None, leg_proofs: Optional[List[LegPriceSourceProof]] = None) -> SpreadValueProof:
        leg_proofs = leg_proofs or []
        entry = self._first_float(position_or_signal if isinstance(position_or_signal, dict) else {}, "entry_spread_value", "entry_debit", "entry_credit")
        current = self._first_float(position_or_signal if isinstance(position_or_signal, dict) else {}, "current_spread_value", "current_debit", "current_credit")
        warnings: List[str] = []
        if entry is not None and current is not None and entry > 0:
            loss_pct = round(max(0.0, (entry - current) / entry) * 100.0, 4)
            profit_pct = round(max(0.0, (current - entry) / entry) * 100.0, 4)
            return SpreadValueProof(
                value_source="ENTRY_CURRENT_SPREAD_FIELDS",
                entry_spread_value=entry,
                current_spread_value=current,
                spread_loss_pct=loss_pct,
                spread_profit_pct=profit_pct,
                true_liquidation_value_available=False,
                used_fallback=False,
                warnings=["PHASE_1A_PROOF_ONLY_TRUE_LEG_LIQUIDATION_NOT_ENFORCED"],
            )
        if len(leg_proofs) >= 2 and all(p.executable_bid_ask_available for p in leg_proofs):
            warnings.append("TRUE_LIQUIDATION_CAN_BE_COMPUTED_IN_PHASE_1B_FROM_SIDE_SPECIFIC_QUOTES")
            return SpreadValueProof(value_source="TRUE_LONG_BID_SHORT_ASK_PROOF_AVAILABLE", true_liquidation_value_available=True, warnings=warnings)
        if leg_proofs:
            warnings.append("SPREAD_VALUE_FALLBACK_OR_UNAVAILABLE_FOR_ONE_OR_MORE_LEGS")
            return SpreadValueProof(value_source="FALLBACK_SINGLE_LEG_OR_PARTIAL_QUOTES", used_fallback=True, warnings=warnings)
        return SpreadValueProof(value_source="UNAVAILABLE", warnings=["NO_OPEN_POSITION_OR_SPREAD_VALUE_CONTEXT"])

    def build_backtest_mode_proof(self, payload: Dict[str, Any] | None = None) -> BacktestModeProof:
        payload = payload or {}
        mode = str(payload.get("mode") or payload.get("backtest_mode") or "NOT_BACKTEST")
        option_replay = payload.get("option_replay") or {}
        if mode == "NOT_BACKTEST":
            return BacktestModeProof()
        exact = mode == "REAL_OPTION_PREMIUM_BACKTEST" or option_replay.get("status") == "OK"
        chain_used = bool(payload.get("option_chain_snapshot_used") or (option_replay.get("chain_snapshots_used") if isinstance(option_replay, dict) else False))
        warning = str(payload.get("warning") or ("Exact option-premium replay used." if exact else "Index-proxy P&L only. Exact option P&L needs historical option candles and option-chain snapshots."))
        impact = "NONE" if exact else "P&L, bid/ask, theta, IV, OI, Greeks and spread liquidation are proxy/partial, not exact option truth."
        return BacktestModeProof(mode=mode, production_path_used=bool(payload.get("production_path_used", False)), exact_option_premium_used=exact, option_chain_snapshot_used=chain_used, missing_data_impact=impact, warning=warning)

    def build_strategy_decision_truth(
        self,
        *,
        decision: StrategyDecision,
        mode: Any,
        chain: OptionChainSnapshot | None = None,
        latency_summary: DecisionLatencySummary | None = None,
    ) -> StrategyDecisionTruth:
        strike = getattr(decision, "strike_selection", None)
        rr = getattr(decision, "risk_reward", None)
        intelligence = (getattr(decision, "decision_intelligence", {}) or {})
        executable_pricing = (intelligence.get("executable_pricing") or {})
        exit_truth = intelligence.get("spread_value_exit_truth") or intelligence.get("exit_truth") or {}
        expiry_selection = (intelligence.get("expiry_selection") or {})
        strike_optimization = (intelligence.get("strike_optimization") or {})
        tradable_opportunity = (intelligence.get("tradable_opportunity") or {})
        trend_maturity = (intelligence.get("trend_maturity") or {})
        backtest_truth = (intelligence.get("backtest_truth") or {})
        loss_attribution = (intelligence.get("loss_attribution") or {})
        leg_proofs = self.build_leg_price_proofs(strike, chain)
        rr_proof = self.build_rr_input_proof(rr, leg_proofs)
        if executable_pricing.get("executable") and executable_pricing.get("executable_rr") is not None:
            rr_proof.input_source = "EXECUTABLE_BID_ASK"
            rr_proof.executable_rr_available = True
            rr_proof.cost_adjusted_rr = executable_pricing.get("executable_rr")
            rr_proof.warnings = [w for w in rr_proof.warnings if not str(w).startswith("RR_INPUT_NOT_PROVEN_EXECUTABLE")]
        spread_proof = self.build_spread_value_proof(leg_proofs=leg_proofs)
        backtest_proof = BacktestModeProof()
        selected_strikes = [
            {
                "strike": p.strike,
                "option_type": p.option_type,
                "transaction": p.transaction,
                "quantity": p.quantity,
                "price_source": p.price_source,
            }
            for p in leg_proofs
        ]
        unique_sources = sorted({p.price_source for p in leg_proofs if p.price_source})
        price_source = "+".join(unique_sources) if unique_sources else "NONE"
        warnings: List[str] = []
        for p in leg_proofs:
            warnings.extend(p.warnings)
        warnings.extend(rr_proof.warnings)
        warnings.extend(spread_proof.warnings)
        final_decision = _as_value(getattr(decision, "status", ""))
        return StrategyDecisionTruth(
            symbol=getattr(decision, "instrument", ""),
            mode=_as_value(mode),
            timestamp=datetime.now().isoformat(),
            decision_id=getattr(decision, "decision_id", ""),
            market_view=str(getattr(getattr(decision, "chart_snapshot", None), "final_direction", "UNKNOWN") or "UNKNOWN"),
            tradable_opportunity_status=str(tradable_opportunity.get("status") or (getattr(decision, "decision_intelligence", {}) or {}).get("action") or (getattr(decision, "decision_intelligence", {}) or {}).get("recommended_action") or "UNKNOWN"),
            tradability_score=tradable_opportunity.get("tradability_score"),
            direction_score=tradable_opportunity.get("direction_score"),
            trend_maturity_status=str(trend_maturity.get("status") or "UNKNOWN"),
            late_entry_reject_reasons=list(trend_maturity.get("reasons") or tradable_opportunity.get("reasons") or []),
            pullback_retest_wait_reason=str(trend_maturity.get("next_action") or tradable_opportunity.get("next_action") or ""),
            selected_strategy=getattr(decision, "selected_strategy", None),
            selected_expiry=(getattr(strike, "expiry", None) if strike is not None else None),
            expiry_source=str(expiry_selection.get("expiry_source") or ("CHAIN_EXPIRY_INHERITED" if strike is not None else "NO_STRIKE_SELECTED")),
            selected_strikes=selected_strikes,
            strike_source=str("STRIKE_COMBINATION_OPTIMIZER" if strike_optimization.get("selected") else ("STRIKE_SELECTION_RESULT" if strike is not None else "NO_STRIKE_SELECTED")),
            spread_width=self._spread_width(strike),
            leg_price_source=price_source,
            midpoint_price_available=any(p.midpoint_price_available for p in leg_proofs),
            executable_bid_ask_available=bool(leg_proofs) and all(p.executable_bid_ask_available for p in leg_proofs),
            executable_rr_available=rr_proof.executable_rr_available,
            rr_input_source=rr_proof.input_source,
            pop_ev_input_source=rr_proof.input_source,
            premium_risk_status=str((getattr(decision, "decision_intelligence", {}) or {}).get("premium_risk_status") or "UNKNOWN"),
            theta_risk_status="SAME_DAY_THETA_DOMINANCE" if bool(getattr(rr, "same_day_theta_dominance", False)) else "UNKNOWN",
            late_entry_status=str(trend_maturity.get("status") or (getattr(decision, "decision_intelligence", {}) or {}).get("late_entry_status") or "UNKNOWN"),
            spread_value_truth_status=str(exit_truth.get("spread_value_truth_status") or spread_proof.value_source),
            executable_liquidation_value=exit_truth.get("executable_liquidation_value"),
            executable_close_cost=exit_truth.get("executable_close_cost"),
            spread_loss_pct=exit_truth.get("spread_loss_pct") or spread_proof.spread_loss_pct,
            spread_profit_pct=exit_truth.get("spread_profit_pct") or spread_proof.spread_profit_pct,
            exit_truth_state=str(exit_truth.get("exit_truth_state") or "UNKNOWN"),
            exit_required=bool(exit_truth.get("exit_required", False)),
            exit_reason=str(exit_truth.get("exit_reason") or ""),
            unsafe_position_reason=str(exit_truth.get("unsafe_position_reason") or ""),
            protection_status=str(exit_truth.get("protection_status") or "UNKNOWN"),
            fill_verification_status=str(exit_truth.get("fill_verification_status") or "UNKNOWN"),
            next_exit_action=str(exit_truth.get("next_exit_action") or ""),
            backtest_mode=str(backtest_truth.get("backtest_mode") or backtest_proof.mode),
            backtest_truth_mode=str(backtest_truth.get("backtest_mode") or backtest_proof.mode),
            production_path_used=bool(backtest_truth.get("production_path_used", False)),
            exact_option_premium_used=bool(backtest_truth.get("exact_option_premium_used", False)),
            option_chain_snapshot_used=bool(backtest_truth.get("option_chain_snapshot_used", False)),
            executable_bid_ask_used=bool(backtest_truth.get("executable_bid_ask_used", False)),
            missing_data_impact=str(backtest_truth.get("missing_data_impact") or ""),
            primary_loss_reason=str(loss_attribution.get("primary_loss_reason") or ""),
            secondary_loss_reasons=list(loss_attribution.get("secondary_loss_reasons") or []),
            loss_attribution_confidence=loss_attribution.get("confidence"),
            loss_attribution_evidence=list(loss_attribution.get("evidence") or []),
            next_fix_area=str(loss_attribution.get("next_fix_area") or ""),
            decision_latency_summary=latency_summary.to_dict() if latency_summary else {},
            rejection_stage=getattr(decision, "rejection_stage", "") or "",
            final_decision=final_decision,
            next_action=str(tradable_opportunity.get("next_action") or (getattr(decision, "decision_intelligence", {}) or {}).get("next_action") or getattr(decision, "final_action", "") or ""),
            warnings=sorted(set(warnings)),
            leg_price_proofs=[p.to_dict() for p in leg_proofs],
            rr_input_proof=rr_proof.to_dict(),
            spread_value_proof=spread_proof.to_dict(),
            backtest_mode_proof=backtest_proof.to_dict(),
            executable_pricing=executable_pricing,
            expiry_candidate_table=list(expiry_selection.get("candidates") or []),
            selected_expiry_score=expiry_selection.get("expiry_score"),
            rejected_expiries=list(expiry_selection.get("rejected_expiries") or []),
            strike_candidate_ranking=list(strike_optimization.get("candidates") or []),
            selected_candidate_reason=str((strike_optimization.get("selected") or {}).get("selected_reason") or strike_optimization.get("reason") or ""),
            rejected_strike_combinations=list(strike_optimization.get("rejected_candidates") or []),
            fair_midpoint_price=executable_pricing.get("midpoint_entry_value"),
            executable_entry_price=executable_pricing.get("entry_debit") or executable_pricing.get("entry_credit"),
            executable_exit_liquidation_price=executable_pricing.get("exit_liquidation_value") or executable_pricing.get("close_cost"),
            midpoint_rr=executable_pricing.get("midpoint_rr"),
            executable_rr=executable_pricing.get("executable_rr"),
        )

    def _row(self, chain: OptionChainSnapshot | None, strike: Any) -> Dict[str, Any]:
        if chain is None or strike is None:
            return {}
        for row in list(getattr(chain, "strikes", []) or []):
            try:
                if abs(float(row.get("strike", -1)) - float(strike)) < 0.01:
                    return row
            except Exception:
                continue
        return {}

    def _first_float(self, row: Dict[str, Any], *keys: str) -> Optional[float]:
        for k in keys:
            v = _float_or_none(row.get(k))
            if v is not None:
                return v
        return None

    def _spread_width(self, strike: StrikeSelectionResult | None) -> Optional[float]:
        legs = list(getattr(strike, "legs", []) or []) if strike is not None else []
        if len(legs) < 2:
            return None
        try:
            strikes = [float(l.strike) for l in legs]
            return round(max(strikes) - min(strikes), 4)
        except Exception:
            return None
