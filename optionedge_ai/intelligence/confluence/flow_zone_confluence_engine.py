from __future__ import annotations

from typing import Any

from .confluence_models import ConfluenceConfig, ZoneOIFlowConfluenceResult


def _d(obj: Any) -> dict[str, Any]:
    if obj is None:
        return {}
    if isinstance(obj, dict):
        return obj
    if hasattr(obj, "to_dict"):
        return obj.to_dict()
    return getattr(obj, "__dict__", {}) or {}


def _safe_float(v: Any, default: float = 0.0) -> float:
    try:
        if v in (None, "", "None", "null"):
            return default
        return float(v)
    except Exception:
        return default


def _impact_bias(value: Any) -> tuple[float, float, float]:
    s = str(value or "").upper()
    bull = 10.0 if "BULL" in s else 0.0
    bear = 10.0 if "BEAR" in s else 0.0
    penalty = 0.0
    if any(x in s for x in ["BLOCK", "WAIT", "REDUCE", "RISK", "LOW_VOLUME", "CLIMAX", "FAKE", "FAILED"]):
        penalty = 8.0
    return bull, bear, penalty


class FlowZoneConfluenceEngine:
    """Fuses zones, OI flow, intraday context, order-flow proxies and trap/fakeout context."""

    def __init__(self, config: ConfluenceConfig | None = None) -> None:
        self.config = config or ConfluenceConfig()

    def evaluate(
        self,
        *,
        zone_result: Any,
        oi_flow_result: Any,
        context_result: Any | None = None,
        order_flow_result: Any | None = None,
        trap_result: Any | None = None,
        premium_risk_result: Any | None = None,
        expiry_risk_result: Any | None = None,
        exit_governance_result: Any | None = None,
        strategy_risk_result: Any | None = None,
        advanced_context_result: Any | None = None,
        max_pain_result: Any | None = None,
        vix_result: Any | None = None,
        volatility_result: Any | None = None,
        strategy_name: str | None = None,
        direction: str | None = None,
    ) -> ZoneOIFlowConfluenceResult:
        z = _d(zone_result); o = _d(oi_flow_result); c = _d(context_result); of = _d(order_flow_result); tr = _d(trap_result)
        pr = _d(premium_risk_result); er = _d(expiry_risk_result); xr = _d(exit_governance_result); sr = _d(strategy_risk_result)
        adv = _d(advanced_context_result); mp = _d(max_pain_result); vx = _d(vix_result); vol = _d(volatility_result)
        symbol = str(z.get("symbol") or o.get("symbol") or "UNKNOWN")
        warnings: list[str] = []
        why_approved: list[str] = []
        why_rejected: list[str] = []
        why_waiting: list[str] = []
        status = "OK"
        score = 50.0
        bullish = 0.0
        bearish = 0.0
        direction = (direction or "").upper()
        strategy = (strategy_name or "").lower()
        if z.get("data_quality") == "INSUFFICIENT" or o.get("oi_data_quality") == "INSUFFICIENT":
            status = "INSUFFICIENT_DATA"
            score -= self.config.missing_data_penalty
            why_waiting.append("Zone or OI flow data is insufficient; confidence reduced without fake assumptions")
        if c and c.get("intraday_context_data_quality") in {"INSUFFICIENT", "PARTIAL"}:
            warnings.append("Intraday context is partial/insufficient; not fabricated")
            if c.get("intraday_context_data_quality") == "INSUFFICIENT":
                score -= 4
        if of and of.get("order_flow_data_quality") in {"INSUFFICIENT", "PROXY_INSUFFICIENT"}:
            warnings.append("Order-flow/tape data is proxy-limited or insufficient")
            score -= 4
        if z.get("price_location") == "AT_DEMAND":
            bullish += 18; why_approved.append("Price is at/near demand zone")
        elif z.get("price_location") == "AT_SUPPLY":
            bearish += 18; why_approved.append("Price is at/near supply zone")
        if str(o.get("options_flow_state")) == "BULLISH_FLOW":
            bullish += 22; why_approved.append("Options flow confirms bullish pressure")
        elif str(o.get("options_flow_state")) == "BEARISH_FLOW":
            bearish += 22; why_approved.append("Options flow confirms bearish pressure")
        if _safe_float(o.get("call_writing_strength")) >= self.config.call_writing_block_threshold and z.get("price_location") in {"AT_SUPPLY", "BETWEEN_DEMAND_SUPPLY"}:
            bearish += 24; why_rejected.append("Strong call writing near supply/resistance downgrades bullish entries")
        if _safe_float(o.get("put_writing_strength")) >= self.config.put_writing_block_threshold and z.get("price_location") in {"AT_DEMAND", "BETWEEN_DEMAND_SUPPLY"}:
            bullish += 24; why_rejected.append("Strong put writing near demand/support downgrades bearish entries")
        covering = str(o.get("covering_only_warning", "")).upper() == "YES"
        if covering:
            score -= self.config.covering_only_penalty
            warnings.append("Covering/unwinding-only move detected; do not chase without zone breakout/retest")
        if c:
            ctx_bias = str(c.get("context_bias") or c.get("day_type") or "NEUTRAL").upper()
            if "BULL" in ctx_bias or "TREND_UP" in ctx_bias:
                bullish += 10
            if "BEAR" in ctx_bias or "TREND_DOWN" in ctx_bias:
                bearish += 10
            b, br, p = _impact_bias(c.get("intraday_context_decision_impact"))
            bullish += b; bearish += br; score -= p * 0.35
            if c.get("intraday_context_decision_impact") in {"WAIT_OR_REDUCE", "WAIT"}:
                why_waiting.append("Intraday context requires wait/reduce until OR/VWAP/CPR confirmation")
        if of:
            for key in ["order_flow_decision_impact", "volume_expansion_status", "aggressive_flow_proxy", "absorption_status", "delta_proxy_divergence", "volume_climax_status"]:
                b, br, p = _impact_bias(of.get(key))
                bullish += b; bearish += br; score -= p * 0.45
            if of.get("low_volume_breakout_warning") == "YES":
                score -= 12; why_waiting.append("Low-volume breakout warning reduces breakout confidence")
            if "CLIMAX" in str(of.get("volume_climax_status", "")).upper():
                why_waiting.append("Volume climax/exhaustion risk detected; not fresh participation")
        zone_oi_agreement = "BULLISH_AGREEMENT" if bullish - bearish >= 16 else "BEARISH_AGREEMENT" if bearish - bullish >= 16 else "CONFLICT_OR_WEAK"
        if str(o.get("oi_signal_conflict")) == "CONFLICT":
            zone_oi_agreement = "CONFLICT"
            warnings.append("OI flow has conflict")
        trap_score = 0.0
        if covering:
            trap_score += 35
        if zone_oi_agreement == "CONFLICT":
            trap_score += 25
        if z.get("zone_rr") is not None and _safe_float(z.get("zone_rr")) < 1.15:
            trap_score += 25; why_waiting.append("RR to next zone is weak")
        if _safe_float(o.get("call_writing_strength")) > 70 and ("call" in strategy or direction == "BULLISH"):
            trap_score += 25
        if _safe_float(o.get("put_writing_strength")) > 70 and ("put" in strategy or direction == "BEARISH"):
            trap_score += 25
        if tr:
            trap_score = max(trap_score, _safe_float(tr.get("trap_confidence")))
            if tr.get("trap_decision_impact") in {"BLOCK", "WAIT", "REDUCE"}:
                why_rejected.append("Trap/fakeout engine warns against chasing current move") if tr.get("trap_decision_impact") == "BLOCK" else why_waiting.append("Trap/fakeout engine requires confirmation")
        for risk_obj, label in ((pr, "premium trap"), (er, "expiry risk"), (xr, "exit governance"), (sr, "strategy risk")):
            impact = str(risk_obj.get(label.split()[0] + "_decision_impact") or risk_obj.get("premium_decision_impact") or risk_obj.get("expiry_decision_impact") or risk_obj.get("exit_decision_impact") or risk_obj.get("strategy_risk_decision_impact") or "").upper()
            if impact == "BLOCK":
                trap_score += 36; why_rejected.append(f"{label.title()} blocks/reduces this trade until risk truth improves")
            elif impact in {"WAIT", "EXIT_ESCALATE"}:
                trap_score += 24; why_waiting.append(f"{label.title()} requires wait/exit escalation")
            elif impact == "REDUCE":
                trap_score += 14; why_waiting.append(f"{label.title()} requires size reduction")
        for risk_obj, label, key in ((mp, "max-pain context", "max_pain_decision_impact"), (vx, "VIX regime", "vix_decision_impact"), (vol, "volatility context", "volatility_decision_impact"), (adv, "advanced context", "advanced_context_decision_impact")):
            impact = str(risk_obj.get(key) or "").upper()
            if impact == "BLOCK":
                trap_score += 34; why_rejected.append(f"{label.title()} blocks/reduces this trade until advanced risk context improves")
            elif impact == "WAIT":
                trap_score += 22; why_waiting.append(f"{label.title()} requires wait/confirmation")
            elif impact == "REDUCE":
                trap_score += 13; why_waiting.append(f"{label.title()} requires size reduction")
            elif impact == "BOOST":
                score += 7; why_approved.append(f"{label.title()} supports trade context")
        if xr.get("exit_escalation_reason"):
            why_waiting.append(str(xr.get("exit_escalation_reason")))
        score += abs(bullish - bearish) * 0.7
        score -= min(42, trap_score * 0.35)
        score = max(0.0, min(100.0, score))
        trap_risk = "HIGH" if trap_score >= self.config.trap_risk_block_threshold else "MEDIUM" if trap_score >= 40 else "LOW"
        if trap_risk == "HIGH":
            why_rejected.append("Trap/fakeout risk is high after zone/OI/context/order-flow fusion")
        if score < self.config.hard_block_score or trap_risk == "HIGH" or (tr and tr.get("trap_decision_impact") == "BLOCK"):
            impact = "BLOCK_OR_REDUCE_UNTIL_CONFIRMATION"
        elif score < self.config.min_approval_score or (tr and tr.get("trap_decision_impact") in {"WAIT", "REDUCE"}):
            impact = "WAIT_FOR_CONFIRMATION"
        else:
            impact = "ALLOW_IF_OTHER_GATES_PASS"
        entry_quality = "A" if score >= 80 else "B" if score >= 68 else "C" if score >= 50 else "D"
        target_quality = "GOOD" if _safe_float(z.get("zone_rr"), 0.0) >= 1.5 else "ACCEPTABLE" if _safe_float(z.get("zone_rr"), 0.0) >= 1.15 else "POOR_OR_UNKNOWN"
        return ZoneOIFlowConfluenceResult(
            symbol=symbol, status=status, zone_oi_agreement=zone_oi_agreement,
            vwap_cpr_pivot_agreement=str(c.get("vwap_cpr_pivot_agreement") or "UNKNOWN"),
            trap_risk=trap_risk, trap_risk_score=round(trap_score, 2), entry_quality=entry_quality, target_quality=target_quality,
            final_confidence_impact=round(score - 50.0, 2), decision_impact=impact,
            why_approved=why_approved, why_rejected=why_rejected, why_waiting=why_waiting,
            exit_escalation_reason="Tighten/exit if open trade hits failed breakout/zone rejection/adverse writing/volume climax" if trap_risk in {"MEDIUM", "HIGH"} or (of and "CLIMAX" in str(of.get("volume_climax_status", "")).upper()) else "",
            warnings=warnings,
            cpr_state=str(c.get("cpr_state", "UNKNOWN")), cpr_width_type=str(c.get("cpr_width_type", "UNKNOWN")), cpr_breakout_status=str(c.get("cpr_breakout_status", "UNKNOWN")),
            pivot_context=str(c.get("pivot_context", "UNKNOWN")), vwap_state=str(c.get("vwap_state", "UNKNOWN")), vwap_slope=str(c.get("vwap_slope", "UNKNOWN")),
            opening_range_status=str(c.get("opening_range_status", "UNKNOWN")), gap_playbook=str(c.get("gap_playbook", "UNKNOWN")), market_profile_state=str(c.get("market_profile_state", "UNKNOWN")),
            poc_vah_val_context=str(c.get("poc_vah_val_context", "UNKNOWN")), day_type=str(c.get("day_type", "UNKNOWN")),
            intraday_context_data_quality=str(c.get("intraday_context_data_quality", "UNKNOWN")), intraday_context_decision_impact=str(c.get("intraday_context_decision_impact", "NEUTRAL")),
            volume_expansion_status=str(of.get("volume_expansion_status", "UNKNOWN")), volume_dryup_status=str(of.get("volume_dryup_status", "UNKNOWN")), absorption_status=str(of.get("absorption_status", "UNKNOWN")),
            aggressive_flow_proxy=str(of.get("aggressive_flow_proxy", "UNKNOWN")), delta_proxy_divergence=str(of.get("delta_proxy_divergence", "UNKNOWN")), volume_climax_status=str(of.get("volume_climax_status", "UNKNOWN")),
            low_volume_breakout_warning=str(of.get("low_volume_breakout_warning", "NO")), order_flow_proxy_confidence=_safe_float(of.get("order_flow_proxy_confidence")), order_flow_data_quality=str(of.get("order_flow_data_quality", "UNKNOWN")), order_flow_decision_impact=str(of.get("order_flow_decision_impact", "NEUTRAL")),
            trap_type=str(tr.get("trap_type", "UNKNOWN")), fake_breakout_status=str(tr.get("fake_breakout_status", "UNKNOWN")), fake_breakdown_status=str(tr.get("fake_breakdown_status", "UNKNOWN")), stop_hunt_status=str(tr.get("stop_hunt_status", "UNKNOWN")),
            failed_orb_status=str(tr.get("failed_orb_status", "UNKNOWN")), failed_vwap_status=str(tr.get("failed_vwap_status", "UNKNOWN")), failed_cpr_status=str(tr.get("failed_cpr_status", "UNKNOWN")), covering_chase_risk=str(tr.get("covering_chase_risk", "UNKNOWN")),
            trap_confidence=_safe_float(tr.get("trap_confidence")), trap_decision_impact=str(tr.get("trap_decision_impact", "NEUTRAL")), trap_explanation=list(tr.get("trap_explanation", [])) if isinstance(tr.get("trap_explanation", []), list) else [str(tr.get("trap_explanation"))],
            premium_trap_status=str(pr.get("premium_trap_status", "UNKNOWN")), premium_expensive_status=str(pr.get("premium_expensive_status", "UNKNOWN")),
            theta_decay_risk=str(pr.get("theta_decay_risk", "UNKNOWN")), iv_crush_risk=str(pr.get("iv_crush_risk", "UNKNOWN")), liquidity_premium_risk=str(pr.get("liquidity_premium_risk", "UNKNOWN")),
            zone_distance_risk=str(pr.get("zone_distance_risk", "UNKNOWN")), rr_to_next_zone_risk=str(pr.get("rr_to_next_zone_risk", "UNKNOWN")), premium_decision_impact=str(pr.get("premium_decision_impact", "NEUTRAL")),
            premium_trap_explanation=list(pr.get("premium_trap_explanation", [])) if isinstance(pr.get("premium_trap_explanation", []), list) else [str(pr.get("premium_trap_explanation", ""))],
            expiry_risk_status=str(er.get("expiry_risk_status", "UNKNOWN")), same_day_expiry_risk=str(er.get("same_day_expiry_risk", "UNKNOWN")), near_expiry_theta_gamma_risk=str(er.get("near_expiry_theta_gamma_risk", "UNKNOWN")),
            expiry_adjustment_risk_detail=str(er.get("expiry_adjustment_risk", "UNKNOWN")), max_pain_context=str(er.get("max_pain_context", "UNPUBLISHED")), expiry_decision_impact=str(er.get("expiry_decision_impact", "NEUTRAL")),
            expiry_risk_explanation=list(er.get("expiry_risk_explanation", [])) if isinstance(er.get("expiry_risk_explanation", []), list) else [str(er.get("expiry_risk_explanation", ""))],
            spread_value_health=str(xr.get("spread_value_health", "UNKNOWN")), spread_collapse_pct=_safe_float(xr.get("spread_collapse_pct")), hard_spread_sl_status=str(xr.get("hard_spread_sl_status", "UNKNOWN")),
            stale_price_exit_block=str(xr.get("stale_price_exit_block", "UNKNOWN")), broker_truth_exit_precedence=str(xr.get("broker_truth_exit_precedence", "ENFORCED")), protection_truth_status=str(xr.get("protection_truth_status", "UNKNOWN")),
            exit_decision_impact=str(xr.get("exit_decision_impact", "NEUTRAL")),
            strategy_risk_governance_status=str(sr.get("strategy_risk_governance_status", "UNKNOWN")), short_premium_restriction=str(sr.get("short_premium_restriction", "UNKNOWN")),
            broker_margin_truth_status=str(sr.get("broker_margin_truth_status", "UNKNOWN")), max_loss_truth_status=str(sr.get("max_loss_truth_status", "UNKNOWN")), small_capital_guard_status=str(sr.get("small_capital_guard_status", "UNKNOWN")),
            strategy_risk_decision_impact=str(sr.get("strategy_risk_decision_impact", "NEUTRAL")), strategy_risk_explanation=list(sr.get("strategy_risk_explanation", [])) if isinstance(sr.get("strategy_risk_explanation", []), list) else [str(sr.get("strategy_risk_explanation", ""))],

            max_pain_status=str(mp.get("max_pain_status", "UNPUBLISHED")), max_pain_value=mp.get("max_pain_value"), distance_from_max_pain=mp.get("distance_from_max_pain"),
            max_pain_reliability=_safe_float(mp.get("max_pain_reliability")), writer_defense_zone=str(mp.get("writer_defense_zone", "UNKNOWN")), expiry_magnet_warning=str(mp.get("expiry_magnet_warning", "NO")),
            max_pain_drift=str(mp.get("max_pain_drift", "UNKNOWN")), max_pain_decision_impact=str(mp.get("max_pain_decision_impact", "NEUTRAL")),
            max_pain_explanation=list(mp.get("max_pain_explanation", [])) if isinstance(mp.get("max_pain_explanation", []), list) else [str(mp.get("max_pain_explanation", ""))],
            india_vix_status=str(vx.get("india_vix_status", "INSUFFICIENT_DATA")), india_vix_value=vx.get("india_vix_value"), vix_regime=str(vx.get("vix_regime", "INSUFFICIENT_DATA")),
            vix_spike_status=str(vx.get("vix_spike_status", "UNKNOWN")), vix_cooldown_status=str(vx.get("vix_cooldown_status", "UNKNOWN")), vix_source_reliability=_safe_float(vx.get("vix_source_reliability")),
            iv_vs_vix_divergence=str(vx.get("iv_vs_vix_divergence", "UNKNOWN")), vix_decision_impact=str(vx.get("vix_decision_impact", "NEUTRAL")),
            vix_explanation=list(vx.get("vix_explanation", [])) if isinstance(vx.get("vix_explanation", []), list) else [str(vx.get("vix_explanation", ""))],
            realized_volatility_state=str(vol.get("realized_volatility_state", "INSUFFICIENT_DATA")), iv_compression_status=str(vol.get("iv_compression_status", "UNKNOWN")),
            volatility_compression_score=_safe_float(vol.get("volatility_compression_score")), breakout_readiness=str(vol.get("breakout_readiness", "UNKNOWN")),
            volatility_expansion_status=str(vol.get("volatility_expansion_status", "UNKNOWN")), fake_breakout_volatility_risk=str(vol.get("fake_breakout_volatility_risk", "UNKNOWN")),
            volatility_decision_impact=str(vol.get("volatility_decision_impact", "NEUTRAL")), volatility_explanation=list(vol.get("volatility_explanation", [])) if isinstance(vol.get("volatility_explanation", []), list) else [str(vol.get("volatility_explanation", ""))],
            advanced_context_status=str(adv.get("advanced_context_status", "INSUFFICIENT_DATA")), advanced_context_score=_safe_float(adv.get("advanced_context_score"), 50.0),
            advanced_context_decision_impact=str(adv.get("advanced_context_decision_impact", "NEUTRAL")),
            advanced_context_why_approved=list(adv.get("advanced_context_why_approved", [])) if isinstance(adv.get("advanced_context_why_approved", []), list) else [str(adv.get("advanced_context_why_approved", ""))],
            advanced_context_why_rejected=list(adv.get("advanced_context_why_rejected", [])) if isinstance(adv.get("advanced_context_why_rejected", []), list) else [str(adv.get("advanced_context_why_rejected", ""))],
            advanced_context_why_waiting=list(adv.get("advanced_context_why_waiting", [])) if isinstance(adv.get("advanced_context_why_waiting", []), list) else [str(adv.get("advanced_context_why_waiting", ""))],
            advanced_context_data_quality=str(adv.get("advanced_context_data_quality", "INSUFFICIENT")),
            metrics={"bullish_score": round(bullish,2), "bearish_score": round(bearish,2), "confluence_score": round(score,2)},
        )
