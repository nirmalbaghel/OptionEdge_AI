from __future__ import annotations
import math
from typing import List

from optionedge_ai.contracts.enums import StrategyFamily
from optionedge_ai.contracts.models import StrategyProfile, StrategyCandidate, RegimeSnapshot, OptionChainSnapshot, VolatilitySnapshot, NewsEventSnapshot, ChartIntelligenceSnapshot
from optionedge_ai.decisioning.strategy_eligibility import StrategyEligibilityGate


class StrategyScorecard:
    """Institutional-style multi-factor strategy scorecard with hard eligibility.

    v11.2 changes:
    - rejects incompatible strategies before score saturation can promote them
    - keeps raw/adjusted/normalized/final scores separately
    - assigns stable ranks after sorting
    """

    def __init__(self, settings=None) -> None:
        self.settings = settings
        self.gate = StrategyEligibilityGate(settings)

    def score(self, profiles: List[StrategyProfile], regime: RegimeSnapshot, chain: OptionChainSnapshot, vol: VolatilitySnapshot, news: NewsEventSnapshot, chart: ChartIntelligenceSnapshot | None = None, chart_weight: float = 15.0, professional_context=None) -> List[StrategyCandidate]:
        out: List[StrategyCandidate] = []
        for p in profiles:
            eligibility = self.gate.evaluate(p, regime, chart, professional_context)
            if not eligibility.approved:
                breakdown = {
                    "base": 0.0, "raw_score": 0.0, "adjusted_score": 0.0,
                    "normalized_score": 0.0, "eligibility_penalty": eligibility.penalty,
                }
                out.append(StrategyCandidate(
                    p, 0.0,
                    [f"Strategy rejected before scoring: {p.name}", *eligibility.reasons],
                    eligibility.reasons,
                    breakdown,
                    raw_score=0.0,
                    normalized_score=0.0,
                    adjusted_score=0.0,
                    final_trade_score=0.0,
                    eligibility_status=eligibility.status,
                    rejection_stage=eligibility.stage,
                    primary_reject_reason=eligibility.primary_reason,
                    secondary_reject_reasons=eligibility.reasons,
                    rejection_severity="WARNING",
                    human_explanation=eligibility.reasons[0] if eligibility.reasons else eligibility.primary_reason,
                ))
                continue

            breakdown = {
                "base": 38.0,
                "regime_fit": 0.0,
                "regime_confidence": (regime.confidence - 50) * 0.18,
                "liquidity": (chain.liquidity_score - 50) * 0.14,
                "spread": (chain.spread_score - 50) * 0.14,
                "oi": (chain.oi_score - 50) * 0.10,
                "news_event": (news.event_score - 50) * 0.18,
                "volatility_edge": 0.0,
                "time_segment": 0.0,
                "chain_intelligence": 0.0,
                "greeks_surface": 0.0,
                "dealer_gamma": 0.0,
                "chart_pattern": 0.0,
                "chart_alignment": 0.0,
                "smart_money_chart": 0.0,
                "global_context": 0.0,
                "institutional_activity": 0.0,
                "order_flow": 0.0,
                "market_profile": 0.0,
                "buyer_seller_edge": 0.0,
                "market_prediction": 0.0,
                "professional_permission": 0.0,
                "eligibility_penalty": eligibility.penalty,
                "penalty": 0.0,
            }
            reasons, penalties = [], list(eligibility.reasons if eligibility.status == "PENALIZED" else [])
            if regime.primary_regime in p.best_regimes:
                breakdown["regime_fit"] += 24
                reasons.append(f"Regime fit: {regime.primary_regime.value}")
            if regime.primary_regime in p.avoid_regimes:
                breakdown["penalty"] -= 38
                penalties.append(f"Avoid regime: {regime.primary_regime.value}")
            if regime.primary_regime.value == "NO_TRADE":
                breakdown["penalty"] -= 100
                penalties.append("No-trade market segment")
            if regime.time_segment == "LUNCH_CHOP" and p.family.value in {"VOLATILITY_BUYING", "DIRECTIONAL_SPREADS"}:
                breakdown["time_segment"] -= 8
                penalties.append("Lunch chop weakens directional/long gamma edge")
            if regime.time_segment == "TREND_DISCOVERY" and p.family.value == "DIRECTIONAL_SPREADS":
                breakdown["time_segment"] += 6
                reasons.append("Time segment supports directional discovery")
            if p.family.value == "VOLATILITY_SELLING" and vol.volatility_state in {"FAVOR_SELLING", "HIGH_IV"}:
                breakdown["volatility_edge"] += 11
                reasons.append("IV/RV profile favors premium selling")
            if p.family.value == "VOLATILITY_BUYING" and vol.volatility_state in {"FAVOR_BUYING", "IV_EXPANSION", "HIGH_IV"}:
                breakdown["volatility_edge"] += 10
                reasons.append("Volatility profile supports long gamma")
            if news.high_impact_nearby and (p.family.value == "VOLATILITY_SELLING" or p.allows_short_gamma):
                breakdown["penalty"] -= 35
                penalties.append("High-impact event penalizes short gamma")
            chain_intel = chain.metadata.get("chain_intelligence") if isinstance(chain.metadata, dict) else None
            if chain_intel:
                breakdown["chain_intelligence"] += (getattr(chain_intel, "liquidity_rank_quality", 50) - 50) * 0.06
                breakdown["chain_intelligence"] += (getattr(chain_intel, "support_resistance_confidence", 50) - 50) * 0.06
                if getattr(chain_intel, "compression_expansion_state", "") == "EXPANSION" and p.family.value == "VOLATILITY_BUYING":
                    breakdown["chain_intelligence"] += 5
                    reasons.append("Chain expansion supports long-vol structures")
                if getattr(chain_intel, "compression_expansion_state", "") == "COMPRESSION" and p.family.value == "VOLATILITY_SELLING":
                    breakdown["chain_intelligence"] += 4
                    reasons.append("Chain compression supports controlled premium selling")
                dealer_gamma = abs(float(getattr(chain_intel, "dealer_gamma_exposure", 0) or 0))
                if dealer_gamma > 1_000_000 and p.allows_short_gamma:
                    breakdown["dealer_gamma"] -= 7
                    penalties.append("Large dealer gamma proxy reduces naked short-gamma confidence")
            if chart:
                chart_component = ((float(chart.chart_score or 0) - 50.0) / 50.0) * float(chart_weight)
                breakdown["chart_pattern"] += chart_component
                if chart.approved:
                    reasons.append(f"MTF chart confirmation: {chart.final_direction} score={chart.chart_score:.1f}")
                    if p.family.value == "DIRECTIONAL_SPREADS":
                        breakdown["chart_alignment"] += 4
                else:
                    if p.family.value == "DIRECTIONAL_SPREADS":
                        breakdown["penalty"] -= 12
                        penalties.append("Directional strategy lacks MTF chart confirmation")
                if chart.breakout_score >= 70 and p.family.value == "VOLATILITY_SELLING":
                    breakdown["penalty"] -= 9
                    penalties.append("Strong chart breakout penalizes short premium")
                if chart.breakout_score >= 60 and p.family.value == "VOLATILITY_BUYING":
                    breakdown["chart_alignment"] += 6
                    reasons.append("Chart breakout supports long-volatility structure")
                smc = (getattr(chart, "metadata", {}) or {}).get("smart_money_chart", {}) if getattr(chart, "metadata", None) else {}
                if smc:
                    smc_dir = str(smc.get("direction", "NEUTRAL")).upper()
                    smc_adj = float(smc.get("adjustment", 0.0) or 0.0)
                    strategy_is_bull = p.name in {"bull_call_spread", "bull_put_spread"}
                    strategy_is_bear = p.name in {"bear_put_spread", "bear_call_spread"}
                    if (strategy_is_bull and smc_dir == "BULLISH") or (strategy_is_bear and smc_dir == "BEARISH"):
                        breakdown["smart_money_chart"] += abs(smc_adj)
                        reasons.append(f"Smart Money chart aligned: {smc_dir}")
                    elif (strategy_is_bull and smc_dir == "BEARISH") or (strategy_is_bear and smc_dir == "BULLISH"):
                        breakdown["smart_money_chart"] -= min(15.0, abs(smc_adj) + 5.0)
                        penalties.append(f"Smart Money chart conflict: {smc_dir}")
                    elif p.family.value == "VOLATILITY_SELLING" and smc.get("hard_reject_flag"):
                        breakdown["smart_money_chart"] -= 14.0
                        penalties.append("Smart Money major event weakens short-volatility edge")
                    else:
                        breakdown["smart_money_chart"] += max(-5.0, min(5.0, smc_adj * 0.35))
                prediction = (getattr(chart, "metadata", {}) or {}).get("market_prediction", {}) if getattr(chart, "metadata", None) else {}
                if prediction:
                    pred_bias = str(prediction.get("market_move_bias", "NEUTRAL")).upper()
                    permission = str(prediction.get("trade_permission_impact", "WAIT_FOR_CONFIRMATION")).upper()
                    entry_grade = str(prediction.get("entry_quality_grade", "C")).upper()
                    no_trade_risk = str(prediction.get("no_trade_risk", "MEDIUM")).upper()
                    fakeout_risk = str(prediction.get("fakeout_risk", "MEDIUM")).upper()
                    premium_decay = str(prediction.get("premium_decay_risk", "MEDIUM")).upper()
                    strategy_is_bull = p.name in {"bull_call_spread", "bull_put_spread"}
                    strategy_is_bear = p.name in {"bear_put_spread", "bear_call_spread"}
                    if permission == "BLOCK_NO_TRADE":
                        breakdown["market_prediction"] -= 45
                        penalties.append("Prediction layer says no-trade zone")
                    elif permission == "WAIT_FOR_CONFIRMATION":
                        breakdown["market_prediction"] -= 10
                        penalties.append("Prediction layer wants candle confirmation")
                    elif permission == "REDUCE_OR_WAIT":
                        breakdown["market_prediction"] -= 7
                        penalties.append("Prediction layer suggests reduced size / wait")
                    elif permission == "ALLOW":
                        breakdown["market_prediction"] += 6
                        reasons.append("Prediction layer allows trade setup")
                    if entry_grade == "A":
                        breakdown["market_prediction"] += 8
                        reasons.append("Prediction entry quality grade A")
                    elif entry_grade == "B":
                        breakdown["market_prediction"] += 4
                    elif entry_grade == "AVOID":
                        breakdown["market_prediction"] -= 22
                        penalties.append("Prediction entry quality says avoid")
                    if (strategy_is_bull and pred_bias == "BULLISH") or (strategy_is_bear and pred_bias == "BEARISH"):
                        breakdown["market_prediction"] += 7
                        reasons.append(f"Prediction bias aligned: {pred_bias}")
                    elif (strategy_is_bull and pred_bias == "BEARISH") or (strategy_is_bear and pred_bias == "BULLISH"):
                        breakdown["market_prediction"] -= 16
                        penalties.append(f"Prediction bias conflict: {pred_bias}")
                    if no_trade_risk == "HIGH":
                        breakdown["market_prediction"] -= 18
                        penalties.append("High no-trade risk")
                    if fakeout_risk == "HIGH" and p.family.value in {"DIRECTIONAL_SPREADS", "VOLATILITY_BUYING"}:
                        breakdown["market_prediction"] -= 12
                        penalties.append("High fakeout risk hurts directional/option-buying entry")
                    if premium_decay == "HIGH" and p.family.value == "VOLATILITY_BUYING":
                        breakdown["market_prediction"] -= 14
                        penalties.append("Premium decay risk hurts option buying")
                    if premium_decay == "HIGH" and p.family.value == "VOLATILITY_SELLING":
                        breakdown["market_prediction"] += 5
                        reasons.append("Premium decay context supports option selling")

            if professional_context:
                gc = professional_context.global_context
                inst = professional_context.institutional_activity
                of = professional_context.order_flow
                mp = professional_context.market_profile
                bs = professional_context.buyer_seller
                breakdown["global_context"] += (gc.global_risk_score - 50) * 0.08
                breakdown["institutional_activity"] += (inst.score - 50) * 0.08
                breakdown["order_flow"] += (of.score - 50) * 0.10
                breakdown["market_profile"] += (mp.score - 50) * 0.05
                missing = (getattr(professional_context, "metadata", {}) or {}).get("missing_context", [])
                if missing:
                    penalties.append("Professional context missing: " + ", ".join(missing[:5]))
                if professional_context.permission == "BLOCK":
                    breakdown["professional_permission"] -= 60
                    penalties.append("Professional context blocked high-risk trading")
                elif professional_context.permission == "REDUCE_SIZE":
                    breakdown["professional_permission"] -= 8
                    penalties.append("Professional context recommends reduced size")
                if p.family.value == "DIRECTIONAL_SPREADS":
                    if of.bias in {"BULLISH", "BEARISH"}:
                        breakdown["order_flow"] += 4
                        reasons.append(f"Order-flow proxy supports directional trade: {of.bias}")
                    if inst.bias != "NEUTRAL":
                        breakdown["institutional_activity"] += 3
                        reasons.append(f"Institutional activity bias: {inst.bias}")
                if p.family.value == "VOLATILITY_BUYING":
                    breakdown["buyer_seller_edge"] += (bs.buyer_score - 50) * 0.10
                    if bs.favored_side == "BUYERS":
                        breakdown["buyer_seller_edge"] += 6
                        reasons.append("Buyer favorability supports long gamma/option buying")
                if p.family.value == "VOLATILITY_SELLING":
                    breakdown["buyer_seller_edge"] += (bs.seller_score - 50) * 0.10
                    if bs.favored_side == "SELLERS":
                        breakdown["buyer_seller_edge"] += 6
                        reasons.append("Seller favorability supports premium selling")
                    if gc.trade_permission == "BLOCK_HIGH_RISK" or news.high_impact_nearby:
                        breakdown["penalty"] -= 18
                        penalties.append("Global/event risk weakens short-volatility edge")
                if mp.profile_state == "INSIDE_VALUE" and p.family.value == "VOLATILITY_SELLING":
                    breakdown["market_profile"] += 3.5
                    reasons.append("Market profile inside value supports controlled selling")
                if mp.profile_state in {"ABOVE_VALUE", "BELOW_VALUE"} and p.family.value in {"DIRECTIONAL_SPREADS", "VOLATILITY_BUYING"}:
                    breakdown["market_profile"] += 3
                    reasons.append(f"Market profile trend context: {mp.profile_state}")
            gq = float(chain.metadata.get("greeks_surface_quality_score", 50) or 50) if isinstance(chain.metadata, dict) else 50
            breakdown["greeks_surface"] += (gq - 50) * 0.06
            if gq < 35 and p.needs_greeks:
                breakdown["penalty"] -= 18
                penalties.append("Greeks/IV surface quality too weak")
            if chain.spread_score < 40:
                breakdown["penalty"] -= 18
                penalties.append("Spread score too weak")
            raw = sum(breakdown.values())
            adjusted = max(0.0, raw)
            final = self._desaturate_score(adjusted)
            normalized = self._sigmoid_score(adjusted)
            breakdown.update({"raw_score": raw, "adjusted_score": adjusted, "normalized_score": normalized, "final_trade_score": final})
            out.append(StrategyCandidate(
                p, round(final, 2), reasons or ["Base eligibility"], penalties,
                {k: round(v, 2) for k, v in breakdown.items()},
                raw_score=round(raw, 2), normalized_score=round(normalized, 2), adjusted_score=round(adjusted, 2),
                final_trade_score=round(final, 2), eligibility_status=eligibility.status,
                rejection_stage="NONE", primary_reject_reason="", secondary_reject_reasons=[], human_explanation="Eligible candidate",
            ))
        out = sorted(out, key=lambda c: (c.eligibility_status == "REJECTED_BEFORE_SCORING", -c.score))
        eligible_rank = 0
        rejected_rank = 0
        for c in out:
            if c.eligibility_status == "REJECTED_BEFORE_SCORING":
                rejected_rank += 1
                c.rank = 10_000 + rejected_rank
            else:
                eligible_rank += 1
                c.rank = eligible_rank
        return sorted(out, key=lambda c: c.rank)

    def _desaturate_score(self, adjusted: float) -> float:
        if adjusted <= 0:
            return 0.0
        if adjusted <= 85:
            return adjusted
        # Smooth cap: 90, 100, 120 no longer all become 100.
        return min(99.0, 85.0 + 14.0 * (1.0 - math.exp(-(adjusted - 85.0) / 28.0)))

    def _sigmoid_score(self, adjusted: float) -> float:
        try:
            return 100.0 / (1.0 + math.exp(-(adjusted - 70.0) / 18.0))
        except OverflowError:
            return 0.0 if adjusted < 70 else 100.0
