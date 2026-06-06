from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from optionedge_ai.contracts.enums import MarketRegime, StrategyFamily
from optionedge_ai.contracts.models import StrategyProfile, RegimeSnapshot, ChartIntelligenceSnapshot


@dataclass
class EligibilityResult:
    status: str = "ELIGIBLE"  # ELIGIBLE | REJECTED_BEFORE_SCORING | PENALIZED
    stage: str = "ELIGIBILITY"
    primary_reason: str = "ELIGIBLE"
    reasons: List[str] = field(default_factory=list)
    penalty: float = 0.0
    metadata: Dict[str, Any] = field(default_factory=dict)

    @property
    def approved(self) -> bool:
        return self.status != "REJECTED_BEFORE_SCORING"


class StrategyEligibilityGate:
    """Hard pre-score gate for regime, chart and strategy-family compatibility.

    Purpose: unsafe or structurally wrong strategies should not reach the top of
    the ranking only to be rejected later by risk/reward. This gate rejects them
    before scoring and writes human-readable reasons to candidate logs.
    """

    SHORT_GAMMA_HARD_REJECT = {
        "delta_neutral_short_straddle",
        "delta_neutral_short_strangle",
        "iron_fly",
    }
    SHORT_PREMIUM_DEFINED_RISK = {"iron_condor", "vrp_harvesting", "expiry_pinning"}
    BULLISH = {"bull_call_spread", "bull_put_spread"}
    BEARISH = {"bear_put_spread", "bear_call_spread"}
    FLEX_DIRECTIONAL = {"debit_spread_momentum", "oi_shift_breakout", "iv_expansion_breakout"}

    def __init__(self, settings=None) -> None:
        self.settings = settings

    def _get(self, path: str, default=None):
        try:
            return self.settings.get(path, default) if self.settings is not None else default
        except Exception:
            return default

    def evaluate(
        self,
        profile: StrategyProfile,
        regime: RegimeSnapshot,
        chart: Optional[ChartIntelligenceSnapshot] = None,
        professional_context: Any = None,
    ) -> EligibilityResult:
        reasons: List[str] = []
        penalty = 0.0
        r = regime.primary_regime
        name = profile.name
        family = profile.family
        chart_dir = (getattr(chart, "final_direction", "NEUTRAL") or "NEUTRAL").upper() if chart else "NEUTRAL"
        chart_conf = float(getattr(chart, "confidence", 0.0) or 0.0) if chart else 0.0
        breakout = float(getattr(chart, "breakout_score", 0.0) or 0.0) if chart else 0.0

        def reject(code: str, message: str, extra: Dict[str, Any] | None = None) -> EligibilityResult:
            return EligibilityResult(
                status="REJECTED_BEFORE_SCORING",
                stage="STRATEGY_ELIGIBILITY",
                primary_reason=code,
                reasons=[message],
                penalty=-999.0,
                metadata={
                    "strategy": name,
                    "family": family.value,
                    "regime": r.value,
                    "chart_direction": chart_dir,
                    "chart_confidence": chart_conf,
                    **(extra or {}),
                },
            )

        if r == MarketRegime.NO_TRADE:
            return reject("NO_TRADE_REGIME", "Market regime is NO_TRADE; no strategy is eligible.")

        # Complex/arbitrage strategies must not be allowed to dominate the ranker
        # unless a dedicated executor and a real arbitrage-edge validator are enabled.
        # In earlier builds synthetic_future_arbitrage was mapped to a generic CE spread,
        # which made the name misleading and repeatedly blocked final execution.
        if name == "synthetic_future_arbitrage":
            enabled = bool(self._get("strategy.synthetic_future_arbitrage.enabled", False))
            dedicated_executor = bool(self._get("strategy.synthetic_future_arbitrage.dedicated_executor_enabled", False))
            require_edge = bool(self._get("strategy.synthetic_future_arbitrage.require_confirmed_edge", True))
            if not enabled:
                return reject("SYNTHETIC_ARBITRAGE_DISABLED", "synthetic_future_arbitrage is disabled until true put-call-parity/basis edge validation is enabled.")
            if not dedicated_executor:
                return reject("SYNTHETIC_ARBITRAGE_EXECUTOR_MISSING", "synthetic_future_arbitrage requires a dedicated arbitrage executor; generic spread fallback is blocked.")
            if require_edge:
                return reject("SYNTHETIC_ARBITRAGE_EDGE_NOT_CONFIRMED", "synthetic_future_arbitrage requires confirmed parity/basis edge net of costs before scoring.")

        if r in {MarketRegime.EVENT_RISK} and family == StrategyFamily.VOLATILITY_SELLING:
            return reject("EVENT_RISK_SHORT_VOL_BLOCK", f"{r.value} blocks volatility-selling/short-gamma strategy {name}.")

        # Trend/breakout hard gate for naked/short-gamma premium structures.
        if r in {MarketRegime.TREND_UP, MarketRegime.TREND_DOWN, MarketRegime.BREAKOUT, MarketRegime.RANGE_EXPANSION}:
            if name in self.SHORT_GAMMA_HARD_REJECT or (family == StrategyFamily.VOLATILITY_SELLING and profile.risk_type == "UNDEFINED_RISK"):
                return reject(
                    "REGIME_STRATEGY_MISMATCH",
                    f"Regime {r.value} conflicts with short-gamma/undefined-risk volatility-selling strategy {name}.",
                )
            if name in self.SHORT_PREMIUM_DEFINED_RISK and (r == MarketRegime.BREAKOUT or breakout >= 70):
                return reject(
                    "SHORT_VOL_BREAKOUT_BLOCK",
                    f"Breakout/strong expansion context conflicts with short-premium strategy {name}.",
                    {"breakout_score": breakout},
                )

        # Explicit directional mismatch.
        if r == MarketRegime.TREND_UP and name in self.BEARISH:
            return reject("REGIME_DIRECTION_CONFLICT", f"TREND_UP conflicts with bearish strategy {name}.")
        if r == MarketRegime.TREND_DOWN and name in self.BULLISH:
            return reject("REGIME_DIRECTION_CONFLICT", f"TREND_DOWN conflicts with bullish strategy {name}.")

        # Chart confirmation hard gate for strongly conflicting chart signals.
        strong_chart = chart_conf >= 65 and chart_dir in {"BULLISH", "BEARISH"}
        if strong_chart:
            if name in self.BULLISH and chart_dir == "BEARISH":
                return reject("CHART_STRATEGY_CONFLICT", f"Bullish strategy {name} conflicts with BEARISH MTF chart confirmation.")
            if name in self.BEARISH and chart_dir == "BULLISH":
                return reject("CHART_STRATEGY_CONFLICT", f"Bearish strategy {name} conflicts with BULLISH MTF chart confirmation.")
            if family == StrategyFamily.VOLATILITY_SELLING and breakout >= 70:
                return reject("SHORT_VOL_CHART_BREAKOUT_BLOCK", f"Strong chart breakout score {breakout:.1f} blocks short-volatility strategy {name}.")


        # Smart Money Chart Intelligence is balanced by default. It hard-rejects only
        # when the chart engine flags a major high-confidence conflict and the selected
        # strategy direction is on the wrong side of that institutional structure.
        smc = (getattr(chart, "metadata", {}) or {}).get("smart_money_chart", {}) if chart else {}
        if smc and smc.get("hard_reject_flag"):
            smc_dir = str(smc.get("major_conflict_direction") or smc.get("direction") or "NEUTRAL").upper()
            smc_conf = float(smc.get("confidence", 0.0) or 0.0)
            if name in self.BULLISH and smc_dir == "BEARISH":
                return reject("SMC_MAJOR_CONFLICT", f"Bullish strategy {name} conflicts with high-confidence bearish Smart Money structure.", {"smc_direction": smc_dir, "smc_confidence": smc_conf})
            if name in self.BEARISH and smc_dir == "BULLISH":
                return reject("SMC_MAJOR_CONFLICT", f"Bearish strategy {name} conflicts with high-confidence bullish Smart Money structure.", {"smc_direction": smc_dir, "smc_confidence": smc_conf})
            if family == StrategyFamily.VOLATILITY_SELLING and smc_dir in {"BULLISH", "BEARISH"} and breakout >= 60:
                return reject("SMC_SHORT_VOL_TRAP_BLOCK", f"Short-volatility strategy {name} blocked by active Smart Money displacement/liquidity event.", {"smc_direction": smc_dir, "smc_confidence": smc_conf})

        # Choppy/lunch chop is not always hard reject, but it reduces confidence.
        if r == MarketRegime.CHOPPY:
            if family in {StrategyFamily.DIRECTIONAL_SPREADS, StrategyFamily.VOLATILITY_BUYING, StrategyFamily.MICROSTRUCTURE}:
                return reject("CHOPPY_DIRECTIONAL_BLOCK", f"CHOPPY regime blocks directional/breakout strategy {name}.")
            penalty -= 18.0
            reasons.append("CHOPPY regime: only tightly-defined range/theta setups allowed with reduced confidence.")
        if str(regime.time_segment).upper() == "LUNCH_CHOP":
            if family in {StrategyFamily.DIRECTIONAL_SPREADS, StrategyFamily.VOLATILITY_BUYING}:
                penalty -= 12.0
                reasons.append("LUNCH_CHOP reduces directional/long-gamma strategy confidence.")
            if family == StrategyFamily.MICROSTRUCTURE and name == "oi_shift_breakout":
                penalty -= 8.0
                reasons.append("LUNCH_CHOP reduces breakout/OI-shift confidence.")

        # Professional context data permission/quality gate.
        if professional_context is not None:
            permission = str(getattr(professional_context, "permission", "ALLOW") or "ALLOW")
            missing = list(getattr(professional_context, "metadata", {}).get("missing_context", []) or [])
            if permission == "BLOCK":
                return reject("PROFESSIONAL_CONTEXT_BLOCK", f"Professional context blocks strategy {name}.", {"missing_context": missing})
            if missing:
                penalty -= min(10.0, 2.0 * len(missing))
                reasons.append("Professional context has missing external inputs: " + ", ".join(missing[:5]))

        status = "PENALIZED" if penalty < 0 else "ELIGIBLE"
        return EligibilityResult(status=status, stage="STRATEGY_ELIGIBILITY", primary_reason="ELIGIBLE", reasons=reasons or ["Strategy passed eligibility gate"], penalty=penalty)


def strategy_direction(profile: StrategyProfile) -> str:
    name = profile.name
    if name in StrategyEligibilityGate.BULLISH:
        return "BULLISH"
    if name in StrategyEligibilityGate.BEARISH:
        return "BEARISH"
    if name in StrategyEligibilityGate.FLEX_DIRECTIONAL:
        return "FLEX_DIRECTIONAL"
    if profile.family == StrategyFamily.VOLATILITY_SELLING:
        return "RANGE_THETA"
    if profile.family == StrategyFamily.VOLATILITY_BUYING:
        return "LONG_GAMMA"
    return "NEUTRAL"
