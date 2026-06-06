from __future__ import annotations
from typing import Any, Dict
from .models import SmallCapitalDecision
from .capital_efficiency_scorer import CapitalEfficiencyScorer
from .premium_affordability_engine import PremiumAffordabilityEngine
from .trade_opportunity_band_engine import TradeOpportunityBandEngine
from .capital_growth_ladder import CapitalGrowthLadder
from .same_day_expiry_guard import SameDaySmallCapitalGuard
from .premium_overpricing_engine import PremiumOverpricingEngine
from .exposure_limit_engine import SmallCapitalExposureLimitEngine
from .paper_shadow_tracker import SmallCapitalPaperShadowTracker


def _f(v: Any, default: float=0.0)->float:
    try:
        if v in (None,"","None","null"):
            return default
        return float(v)
    except Exception:
        return default


def _i(v: Any, default: int=0)->int:
    try:
        if v in (None,"","None","null"):
            return default
        return int(round(float(v)))
    except Exception:
        return default


class SmallCapitalStrategyGovernor:
    """Institutional-grade small-capital governor used identically by PAPER/LIVE.

    It optimizes for capital-efficient opportunities while enforcing non-negotiable
    small-account risk floors.  It does not promise profits; it blocks trades that
    are structurally capital-destructive and preserves B/C opportunity modes so the
    system does not become endlessly tradeless.
    """
    DEFINED_RISK = {"BULL_CALL_SPREAD","BEAR_PUT_SPREAD","BULL_PUT_SPREAD","BEAR_CALL_SPREAD","IRON_CONDOR","IRON_FLY","CALENDAR_SPREAD","DIAGONAL_SPREAD","DEBIT_SPREAD_MOMENTUM","BACKSPREAD","IV_EXPANSION_BREAKOUT"}
    RESTRICT_SMALL = {"NAKED_CALL","NAKED_PUT","SHORT_STRADDLE","SHORT_STRANGLE","RATIO_SPREAD","SYNTHETIC_FUTURE_ARBITRAGE","DELTA_NEUTRAL_SHORT_STRADDLE","DELTA_NEUTRAL_SHORT_STRANGLE","GAMMA_SCALPING"}
    CREDIT_OR_RANGE = {"IRON_CONDOR","IRON_FLY","BULL_PUT_SPREAD","BEAR_CALL_SPREAD","VRP_HARVESTING"}
    CONVEX_BREAKOUT = {"BACKSPREAD","IV_EXPANSION_BREAKOUT","DEBIT_SPREAD_MOMENTUM","BULL_CALL_SPREAD","BEAR_PUT_SPREAD"}

    def __init__(self, config: Dict[str, Any] | None = None) -> None:
        self.cfg = config or {}
        self.enabled = bool(self.cfg.get("enabled", True))
        self.min_score = float(self.cfg.get("min_capital_efficiency_score", 62.0))
        self.micro_min_score = float(self.cfg.get("micro_capital_min_score", 78.0))
        self.allow_b_grade = bool(self.cfg.get("allow_b_grade_reduced_size", True))
        self.allow_c_grade_paper_track = bool(self.cfg.get("allow_c_grade_paper_tracking", True))
        self.max_capital_use_pct = float(self.cfg.get("max_capital_use_pct", 4.0))
        self.scorer = CapitalEfficiencyScorer(); self.afford = PremiumAffordabilityEngine(); self.band_engine = TradeOpportunityBandEngine(); self.ladder = CapitalGrowthLadder()
        self.same_day = SameDaySmallCapitalGuard(self.cfg)
        self.premium_pricing = PremiumOverpricingEngine(self.cfg)
        self.exposure = SmallCapitalExposureLimitEngine(self.cfg)
        self.shadow_tracker = SmallCapitalPaperShadowTracker(self.cfg.get("shadow_log_path", "data/logs/small_capital_shadow"))

    def evaluate(self, *, candidate: Dict[str, Any], available_capital: float, lot_size: int = 0, mode: str = "PAPER") -> SmallCapitalDecision:
        strategy = str(candidate.get("strategy") or candidate.get("selected_strategy") or candidate.get("candidate_strategy") or "UNKNOWN").upper()
        required = _f(candidate.get("required_capital") or candidate.get("capital_required") or candidate.get("max_loss") or candidate.get("premium_outflow"))
        premium = _f(candidate.get("premium_outflow") or candidate.get("debit") or candidate.get("net_debit"))
        lot = max(_i(lot_size or candidate.get("lot_size")), 1)
        cap = float(available_capital or 0.0)
        daily_loss_pct = (_f(candidate.get("daily_realized_loss")) / max(cap, 1.0) * 100.0) if cap else 0.0
        growth = self.ladder.resolve(cap, _f(candidate.get("drawdown_pct")), consecutive_losses=_i(candidate.get("consecutive_losses") or candidate.get("loss_streak")), winning_streak=_i(candidate.get("winning_streak") or candidate.get("win_streak")), daily_realized_loss_pct=daily_loss_pct)
        max_risk = round(cap * growth.max_risk_pct / 100.0 * max(0.10, growth.size_multiplier), 2)

        enriched = {**candidate, "required_capital": required, "premium_outflow": premium}
        score_info = self.scorer.score(enriched)
        score = float(score_info["capital_efficiency_score"])
        same_day = self.same_day.evaluate(strategy=strategy, candidate=enriched, available_capital=cap, efficiency_score=score)
        premium_check = self.premium_pricing.evaluate(strategy=strategy, candidate=enriched)
        exposure = self.exposure.evaluate(candidate=enriched, available_capital=cap, required_capital=required, max_risk_allowed=max_risk, growth_phase=growth.phase)
        afford = self.afford.evaluate(available_capital=cap, required_capital=required, max_risk_allowed=max_risk, premium_outflow=premium)

        # Strategy-context alpha-seeking adjustment before banding.
        regime = str(candidate.get("regime") or candidate.get("market_regime") or candidate.get("primary_regime") or "").upper()
        if regime in {"BREAKOUT", "TREND_UP", "TREND_DOWN", "RANGE_EXPANSION"} and strategy in self.CONVEX_BREAKOUT:
            score = min(100.0, score + 4.0)
            score_info["capital_context_bonus"] = 4.0
        if regime in {"SIDEWAYS", "LOW_VOL", "RANGE"} and strategy in self.CREDIT_OR_RANGE and _f(candidate.get("iv_rank")) >= 45:
            score = min(100.0, score + 3.0)
            score_info["range_income_bonus"] = 3.0
        if strategy in self.RESTRICT_SMALL and growth.phase in {"MICRO_CAPITAL", "SMALL_CAPITAL", "DEFENSIVE_RECOVERY"}:
            score = max(0.0, score - 20.0)
            score_info["restricted_strategy_penalty"] = 20.0

        band = self.band_engine.band(score)
        threshold = self.micro_min_score if growth.phase in {"MICRO_CAPITAL", "DEFENSIVE_RECOVERY"} else self.min_score
        reasons: list[str] = []
        warnings: list[str] = []
        if strategy in self.RESTRICT_SMALL and growth.phase in {"MICRO_CAPITAL", "SMALL_CAPITAL", "DEFENSIVE_RECOVERY"}:
            reasons.append(f"{strategy} is restricted for {growth.phase}; use capital-efficient defined-risk structures first.")
        if strategy not in self.DEFINED_RISK and growth.phase in {"MICRO_CAPITAL", "DEFENSIVE_RECOVERY"}:
            reasons.append("Micro/defensive capital requires narrow defined-risk structures only.")
        if not afford["approved"]:
            reasons.append(str(afford["reason"]))
        if not same_day["approved"]:
            reasons.extend(same_day.get("reasons", []))
        if not premium_check["approved"]:
            reasons.extend(premium_check.get("reasons", []))
        if not exposure["approved"]:
            reasons.extend(exposure.get("reasons", []))
        if score < threshold:
            reasons.append(f"Capital efficiency score {score:.1f} is below required {threshold:.1f}.")
        cap_use_pct = float(afford.get("capital_use_pct") or 0.0)
        if cap_use_pct > self.max_capital_use_pct:
            reasons.append(f"Capital use {cap_use_pct:.2f}% exceeds max {self.max_capital_use_pct:.2f}%.")
        if exposure.get("throttle") in {"ANTI_OVERSIZE_AFTER_WIN_STREAK", "CAUTION_AFTER_LOSS"}:
            warnings.append(str(exposure.get("throttle")))

        mode_u = str(mode or "PAPER").upper()
        paper_shadow_track = False
        approved = False
        action = "REJECT_OR_WAIT"
        suggested_lots = 0
        if not reasons and band == "A_GRADE_TRADE":
            approved = True; action = "ALLOW"; suggested_lots = 1
        elif not reasons and band == "B_GRADE_REDUCED_SIZE" and self.allow_b_grade:
            approved = True; action = "ALLOW_REDUCED_SIZE"; suggested_lots = 1
        elif not reasons and band == "C_GRADE_PAPER_ONLY" and self.allow_c_grade_paper_track:
            paper_shadow_track = True
            action = "PAPER_ONLY_TRACK"
            approved = mode_u in {"PAPER", "SHADOW", "RESEARCH"}
            suggested_lots = 1 if approved else 0
            warnings.append("C-grade opportunity is tracked in paper/shadow only; live execution is not allowed.")
        if approved and band == "A_GRADE_TRADE" and cap > 150000 and required > 0 and required * 2 <= max_risk and exposure.get("throttle") not in {"ANTI_OVERSIZE_AFTER_WIN_STREAK", "LOSS_CLUSTER_THROTTLE"}:
            suggested_lots = 2
        if approved and growth.size_multiplier < 1.0:
            suggested_lots = max(1, int(suggested_lots * growth.size_multiplier))

        status = "APPROVED" if approved else ("PAPER_ONLY" if paper_shadow_track else "BLOCKED")
        reason_text = "; ".join(reasons or warnings) if (reasons or warnings) else "Capital-efficient opportunity passed small-capital optimizer, expiry, premium, exposure and affordability gates."
        diagnostics = {"growth_ladder": growth.to_dict(), "score": score_info, "affordability": afford, "same_day_guard": same_day, "premium_overpricing": premium_check, "exposure_limits": exposure, "warnings": warnings, "mode": mode}
        decision = SmallCapitalDecision(approved, status, growth.phase, strategy, round(score, 2), required, cap, max_risk, suggested_lots, suggested_lots*lot, band, action, reason_text, diagnostics=diagnostics, strategy_rank_score=_f(candidate.get("small_capital_pre_rank_score")), same_day_status=str(same_day.get("status")), premium_pricing_status=str(premium_check.get("status")), exposure_status=str(exposure.get("status")), paper_shadow_track=paper_shadow_track)
        if paper_shadow_track:
            try:
                self.shadow_tracker.record(decision.to_dict())
            except Exception:
                pass
        return decision
