
from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime, time
from math import isfinite
from typing import Any, Dict, List, Optional, Sequence, Tuple

from optionedge_ai.contracts.enums import MarketRegime, OptionType, TransactionType
from optionedge_ai.contracts.models import OptionChainSnapshot, OptionLeg, StrategyProfile, StrikeSelectionResult
from optionedge_ai.greeks.black_scholes import BlackScholesEngine
from optionedge_ai.greeks.implied_volatility_solver import ImpliedVolatilitySolver


def _f(value: Any, default: float = 0.0) -> float:
    try:
        v = float(value)
        return v if isfinite(v) else default
    except Exception:
        return default


def _s(value: Any, default: str = "") -> str:
    return str(value if value not in (None, "") else default)


@dataclass(frozen=True)
class StrategyRuleSpec:
    name: str
    family: str
    structure_type: str
    market_conditions: Tuple[str, ...]
    avoid_conditions: Tuple[str, ...]
    volatility_conditions: Tuple[str, ...]
    skew_conditions: Tuple[str, ...]
    expiry_suitability: Tuple[str, ...]
    entry_triggers: Tuple[str, ...]
    exit_triggers: Tuple[str, ...]
    risk_model: str
    max_loss_model: str
    margin_model: str
    liquidity_rule: str
    repair_rule: str
    when_not_to_trade: Tuple[str, ...]
    min_rr: float = 1.3
    min_pop: float = 0.45
    min_quality: float = 60.0
    allows_same_day: bool = False
    defined_risk: bool = True
    complexity: str = "STANDARD"


@dataclass
class StrategyEvaluation:
    strategy: str
    approved: bool
    score: float
    status: str
    action: str
    reasons: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    blockers: List[str] = field(default_factory=list)
    required_regime: str = ""
    volatility_condition: str = ""
    skew_condition: str = ""
    expiry_suitability: str = ""
    risk_model: str = ""
    repair_rule: str = ""
    dashboard_row: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "strategy": self.strategy,
            "approved": self.approved,
            "score": round(float(self.score), 2),
            "status": self.status,
            "action": self.action,
            "reasons": " | ".join(self.reasons[:8]),
            "warnings": " | ".join(self.warnings[:8]),
            "blockers": " | ".join(self.blockers[:8]),
            "required_regime": self.required_regime,
            "volatility_condition": self.volatility_condition,
            "skew_condition": self.skew_condition,
            "expiry_suitability": self.expiry_suitability,
            "risk_model": self.risk_model,
            "repair_rule": self.repair_rule,
            **self.dashboard_row,
        }


class StrategyLegToolkit:
    """Deterministic option-leg construction helpers using only live chain data."""
    def __init__(self, risk_free_rate: float = 0.065, fallback_iv: float = 0.18) -> None:
        self.bs = BlackScholesEngine()
        self.iv_solver = ImpliedVolatilitySolver()
        self.risk_free_rate = risk_free_rate
        self.fallback_iv = fallback_iv

    def strikes(self, chain: OptionChainSnapshot) -> List[float]:
        strikes = sorted({_f(r.get("strike"), -1) for r in chain.strikes if _f(r.get("strike"), -1) > 0})
        return strikes

    def atm(self, chain: OptionChainSnapshot) -> float:
        strikes = self.strikes(chain)
        if chain.atm_strike:
            return self.nearest(float(chain.atm_strike), strikes)
        return self.nearest(float(chain.spot_price), strikes) if strikes else round(float(chain.spot_price) / 100.0) * 100.0

    def step(self, chain: OptionChainSnapshot) -> float:
        strikes = self.strikes(chain)
        diffs = sorted({round(abs(strikes[i] - strikes[i-1]), 4) for i in range(1, len(strikes)) if strikes[i] != strikes[i-1]})
        return float(diffs[0]) if diffs else 100.0

    def nearest(self, desired: float, strikes: Sequence[float]) -> float:
        return min(strikes, key=lambda x: abs(float(x)-float(desired))) if strikes else desired

    def row(self, chain: OptionChainSnapshot, strike: float) -> Dict[str, Any]:
        for row in chain.strikes:
            if abs(_f(row.get("strike"), -999999) - float(strike)) < 0.01:
                return row
        return {}

    def side(self, opt: OptionType) -> str:
        return "ce" if opt == OptionType.CE else "pe"

    def quality(self, chain: OptionChainSnapshot, strike: float, opt: OptionType) -> float:
        row = self.row(chain, strike)
        side = self.side(opt)
        return _f(row.get(f"{side}_quality"), _f(row.get("quality"), 0.0))

    def mid_price(self, chain: OptionChainSnapshot, strike: float, opt: OptionType) -> Optional[float]:
        row = self.row(chain, strike)
        side = self.side(opt)
        bid = _f(row.get(f"{side}_bid"), 0.0)
        ask = _f(row.get(f"{side}_ask"), 0.0)
        ltp = _f(row.get(f"{side}_ltp"), 0.0)
        if bid > 0 and ask > 0 and ask >= bid:
            return round((bid + ask) / 2.0, 2)
        return round(ltp, 2) if ltp > 0 else None

    def choose(self, chain: OptionChainSnapshot, desired: float, opt: OptionType, *, direction: str = "nearest", min_quality: float = 0.0) -> float:
        strikes = self.strikes(chain)
        if not strikes:
            return desired
        if direction == "above":
            candidates = [s for s in strikes if s >= desired] or strikes
        elif direction == "below":
            candidates = [s for s in strikes if s <= desired] or strikes
        else:
            candidates = strikes
        scored = []
        for s in candidates:
            dist = abs(float(s)-float(desired)) / max(1.0, abs(float(chain.spot_price))) * 100.0
            q = self.quality(chain, s, opt)
            oi = _f(self.row(chain, s).get(f"{self.side(opt)}_oi"), 0.0)
            liquidity_bonus = min(20.0, oi / 100000.0)
            quality_penalty = 25.0 if q < min_quality else 0.0
            scored.append((q + liquidity_bonus - dist - quality_penalty, s))
        return max(scored)[1]

    def leg(self, chain: OptionChainSnapshot, strike: float, opt: OptionType, tx: TransactionType, qty: int, *, expiry: Optional[str] = None) -> OptionLeg:
        strike = self.nearest(strike, self.strikes(chain))
        price = self.mid_price(chain, strike, opt)
        iv = self.estimate_iv(chain, strike, opt, price, expiry or chain.expiry)
        t = self.time_to_expiry(expiry or chain.expiry)
        g = self.bs.greeks(chain.spot_price, strike, t, self.risk_free_rate, iv, opt)
        return OptionLeg(chain.instrument, expiry or chain.expiry, strike, opt, tx, int(qty)).with_price_and_greeks(price, round(g.delta,4), round(g.gamma,8), round(g.theta,4), round(g.vega,4))

    def estimate_iv(self, chain: OptionChainSnapshot, strike: float, opt: OptionType, price: Optional[float], expiry: str) -> float:
        row = self.row(chain, strike)
        side = self.side(opt)
        row_iv = _f(row.get(f"{side}_iv"), _f(row.get("iv"), 0.0))
        if row_iv > 0:
            return max(0.03, min(2.5, row_iv / 100.0 if row_iv > 3.0 else row_iv))
        if not price or price <= 0:
            return self.fallback_iv
        try:
            return max(0.03, min(2.5, self.iv_solver.solve(float(price), chain.spot_price, strike, self.time_to_expiry(expiry), self.risk_free_rate, opt)))
        except Exception:
            return self.fallback_iv

    def time_to_expiry(self, expiry: str) -> float:
        try:
            exp_date = datetime.fromisoformat(str(expiry)[:10]).date()
            exp_dt = datetime.combine(exp_date, time(15,30))
            return max(1/365.0, (exp_dt - datetime.now()).total_seconds() / (365.0*24*3600))
        except Exception:
            return max(1/365.0, 3/365.0)

    def far_expiry(self, chain: OptionChainSnapshot) -> Optional[str]:
        meta = chain.metadata or {}
        return meta.get("next_expiry") or meta.get("far_expiry") or meta.get("next_weekly_expiry")


class ProfessionalStrategyEngine:
    spec: StrategyRuleSpec

    def __init__(self, toolkit: StrategyLegToolkit | None = None) -> None:
        self.toolkit = toolkit or StrategyLegToolkit()

    @property
    def name(self) -> str:
        return self.spec.name

    def evaluate(self, *, profile: StrategyProfile, chain: OptionChainSnapshot, regime: Any, volatility_report: Any = None, chart: Any = None, prediction: Dict[str, Any] | None = None, context: Dict[str, Any] | None = None) -> StrategyEvaluation:
        meta = chain.metadata or {}
        current_regime = _s(getattr(regime, "primary_regime", regime), "UNKNOWN")
        current_regime = current_regime.split(".")[-1]
        vol_regime = _s(getattr(volatility_report, "vol_regime", meta.get("vol_regime")), _s(getattr(volatility_report, "volatility_state", "UNKNOWN")))
        iv_rank = _f(getattr(volatility_report, "iv_rank", meta.get("iv_rank")), 0.0)
        expected_move_pct = _f(getattr(volatility_report, "expected_move_pct", meta.get("expected_move_pct")), 0.0)
        put_skew = _f(getattr(volatility_report, "put_skew", meta.get("put_skew")), 0.0)
        call_skew = _f(getattr(volatility_report, "call_skew", meta.get("call_skew")), 0.0)
        chart_dir = _s(getattr(chart, "final_direction", meta.get("chart_direction")), "NEUTRAL").upper()
        chart_score = _f(getattr(chart, "chart_score", meta.get("chart_score")), 50.0)
        pred = prediction or meta.get("market_prediction") or {}
        premium_decay = _s(pred.get("premium_decay_risk"), "MEDIUM").upper()
        blockers: List[str] = []
        reasons: List[str] = []
        warnings: List[str] = []
        score = 50.0

        if current_regime in self.spec.market_conditions:
            score += 18.0; reasons.append(f"Regime supported: {current_regime}")
        elif current_regime in self.spec.avoid_conditions:
            score -= 35.0; blockers.append(f"Unsupported regime for strategy: {current_regime}")
        else:
            score -= 8.0; warnings.append(f"Regime not ideal: {current_regime}")

        if any(v in vol_regime.upper() for v in self.spec.volatility_conditions):
            score += 12.0; reasons.append(f"Volatility context supported: {vol_regime}")
        if "HIGH_IV" in self.spec.volatility_conditions and iv_rank >= 65:
            score += 8.0; reasons.append(f"IV rank supports strategy: {iv_rank:.1f}")
        if "LOW_IV" in self.spec.volatility_conditions and 0 < iv_rank <= 35:
            score += 8.0; reasons.append(f"Low IV rank supports strategy: {iv_rank:.1f}")
        if self.spec.family == "VOLATILITY_SELLING" and premium_decay == "HIGH":
            score += 5.0; reasons.append("Premium decay supports short-vol structure")
        if self.spec.family == "VOLATILITY_BUYING" and premium_decay == "HIGH":
            score -= 10.0; warnings.append("High premium decay hurts long-vol structure")

        if self.spec.family == "DIRECTIONAL_SPREADS":
            bullish = self.name in {"bull_call_spread", "bull_put_spread", "debit_spread_momentum"}
            bearish = self.name in {"bear_put_spread", "bear_call_spread"}
            if chart_score >= 65 and ((bullish and chart_dir == "BULLISH") or (bearish and chart_dir == "BEARISH") or self.name == "debit_spread_momentum"):
                score += 12.0; reasons.append(f"Chart alignment supports directional strategy: {chart_dir} {chart_score:.1f}")
            elif bullish or bearish:
                score -= 14.0; warnings.append("Directional strategy lacks strong chart alignment")

        if self.name in {"iron_condor", "iron_fly", "expiry_pinning", "vrp_harvesting"}:
            if expected_move_pct and expected_move_pct > 1.2:
                score -= 12.0; warnings.append(f"Expected move too wide for short range structure: {expected_move_pct:.2f}%")
            if abs(put_skew - call_skew) > 0.12 and self.name in {"iron_condor", "iron_fly"}:
                score -= 8.0; warnings.append("Skew is one-sided; wings must remain defined-risk")
        if self.name in {"calendar_spread", "diagonal_spread"} and not self.toolkit.far_expiry(chain):
            blockers.append("Far/next expiry unavailable for calendar/diagonal strategy")
            score -= 40.0
        if self.name in {"ratio_spread", "synthetic_future_arbitrage"} and not bool(meta.get("margin_safe", False)):
            warnings.append("Complex margin-sensitive strategy requires downstream margin approval")
            score -= 8.0

        if not chain.strikes:
            blockers.append("Option chain rows unavailable")
            score = min(score, 10.0)
        quality_floor = _f(getattr(chain, "liquidity_score", 0.0), 0.0)
        if quality_floor < self.spec.min_quality:
            warnings.append(f"Chain liquidity below strategy floor: {quality_floor:.1f} < {self.spec.min_quality:.1f}")
            score -= min(20.0, (self.spec.min_quality - quality_floor) * 0.35)

        score = max(0.0, min(100.0, score))
        approved = score >= self.spec.min_quality and not blockers
        status = "APPROVED" if approved else "BLOCKED" if blockers else "WAIT_FOR_BETTER_SETUP"
        action = "ALLOW_STRATEGY_ENGINE" if approved else "REJECT_STRATEGY_ENGINE"
        return StrategyEvaluation(
            strategy=self.name, approved=approved, score=score, status=status, action=action,
            reasons=reasons, warnings=warnings, blockers=blockers,
            required_regime=", ".join(self.spec.market_conditions), volatility_condition=", ".join(self.spec.volatility_conditions),
            skew_condition=", ".join(self.spec.skew_conditions), expiry_suitability=", ".join(self.spec.expiry_suitability),
            risk_model=self.spec.risk_model, repair_rule=self.spec.repair_rule,
            dashboard_row={
                "structure_type": self.spec.structure_type,
                "defined_risk": self.spec.defined_risk,
                "complexity": self.spec.complexity,
                "entry_triggers": " | ".join(self.spec.entry_triggers),
                "exit_triggers": " | ".join(self.spec.exit_triggers),
                "max_loss_model": self.spec.max_loss_model,
                "margin_model": self.spec.margin_model,
                "liquidity_rule": self.spec.liquidity_rule,
                "when_not_to_trade": " | ".join(self.spec.when_not_to_trade),
            },
        )

    def build_legs(self, chain: OptionChainSnapshot, qty: int) -> List[OptionLeg]:
        raise NotImplementedError

    def to_strike_selection_result(self, chain: OptionChainSnapshot, qty: int, evaluation: StrategyEvaluation | None = None) -> StrikeSelectionResult:
        legs = self.build_legs(chain, qty)
        rejected = []
        if evaluation and (evaluation.blockers or evaluation.warnings):
            rejected.append({"strategy_factory_status": evaluation.status, "blockers": evaluation.blockers, "warnings": evaluation.warnings})
        return StrikeSelectionResult(self.name, chain.expiry, legs, chain.liquidity_score, chain.spread_score, self._reason(evaluation), rejected)

    def _reason(self, evaluation: StrategyEvaluation | None) -> str:
        if not evaluation:
            return f"{self.name}: built by Strategy Factory 2.0 dedicated engine"
        return f"{self.name}: {evaluation.status} score={evaluation.score:.1f}; " + "; ".join((evaluation.reasons or evaluation.warnings or evaluation.blockers)[:3])

    def _atm_step(self, chain: OptionChainSnapshot) -> Tuple[float, float]:
        return self.toolkit.atm(chain), self.toolkit.step(chain)

    def _otm_call(self, chain: OptionChainSnapshot, n: int = 1) -> float:
        atm, step = self._atm_step(chain)
        return self.toolkit.choose(chain, atm + step*n, OptionType.CE, direction="above", min_quality=35)

    def _otm_put(self, chain: OptionChainSnapshot, n: int = 1) -> float:
        atm, step = self._atm_step(chain)
        return self.toolkit.choose(chain, atm - step*n, OptionType.PE, direction="below", min_quality=35)

    def _direction(self, chain: OptionChainSnapshot) -> str:
        meta = chain.metadata or {}
        return _s(meta.get("chart_direction") or meta.get("regime_direction") or meta.get("direction"), "BULLISH").upper()
