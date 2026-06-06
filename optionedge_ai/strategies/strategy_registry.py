from __future__ import annotations
from typing import Dict, Iterable, List
from optionedge_ai.contracts.enums import MarketRegime, StrategyFamily
from optionedge_ai.contracts.models import StrategyProfile

class StrategyRegistry:
    """Registry of 20 institutional-grade options strategy profiles.

    Strategy classes can be plugged later; this profile registry is used by the
    scoring and selection engine today.
    """
    def __init__(self) -> None:
        self._profiles: Dict[str, StrategyProfile] = {}
        self._load_defaults()

    def _add(self, p: StrategyProfile) -> None:
        self._profiles[p.name] = p

    def _load_defaults(self) -> None:
        S = StrategyProfile; M = MarketRegime; F = StrategyFamily
        self._add(S("delta_neutral_short_straddle", F.VOLATILITY_SELLING, [M.SIDEWAYS, M.LOW_VOL], [M.EVENT_RISK, M.BREAKOUT, M.HIGH_VOL], "UNDEFINED_RISK", "ATM straddle with delta hedge discipline", 1.2))
        self._add(S("delta_neutral_short_strangle", F.VOLATILITY_SELLING, [M.SIDEWAYS, M.LOW_VOL], [M.EVENT_RISK, M.BREAKOUT], "UNDEFINED_RISK", "OTM strangle with hedges/risk caps", 1.3))
        self._add(S("iron_condor", F.VOLATILITY_SELLING, [M.SIDEWAYS, M.LOW_VOL], [M.BREAKOUT, M.EVENT_RISK], "DEFINED_RISK", "Defined-risk short volatility range strategy", 1.4))
        self._add(S("iron_fly", F.VOLATILITY_SELLING, [M.SIDEWAYS, M.EXPIRY_GAMMA], [M.BREAKOUT, M.HIGH_VOL], "DEFINED_RISK", "ATM short premium with wings", 1.3))
        self._add(S("vrp_harvesting", F.VOLATILITY_SELLING, [M.SIDEWAYS, M.LOW_VOL], [M.EVENT_RISK, M.HIGH_VOL], "CONTROLLED", "Implied vs realized volatility premium harvesting", 1.5))
        self._add(S("long_straddle", F.VOLATILITY_BUYING, [M.EVENT_RISK, M.BREAKOUT, M.RANGE_EXPANSION], [M.SIDEWAYS, M.LOW_VOL], "DEFINED_RISK", "ATM long gamma event/move strategy", 1.5))
        self._add(S("long_strangle", F.VOLATILITY_BUYING, [M.EVENT_RISK, M.RANGE_EXPANSION], [M.CHOPPY, M.SIDEWAYS], "DEFINED_RISK", "Cheaper long volatility tail move strategy", 1.6))
        self._add(S("gamma_scalping", F.VOLATILITY_BUYING, [M.EXPIRY_GAMMA, M.HIGH_VOL, M.RANGE_EXPANSION], [M.LOW_VOL, M.CHOPPY], "DYNAMIC_HEDGE", "Long gamma with repeated delta hedging", 1.2))
        self._add(S("iv_expansion_breakout", F.VOLATILITY_BUYING, [M.BREAKOUT, M.RANGE_EXPANSION], [M.SIDEWAYS], "DEFINED_RISK", "Enter before/at IV expansion with trend confirmation", 1.6))
        self._add(S("bull_call_spread", F.DIRECTIONAL_SPREADS, [M.TREND_UP, M.BREAKOUT], [M.TREND_DOWN, M.CHOPPY], "DEFINED_RISK", "Controlled bullish debit spread", 1.5))
        self._add(S("bear_put_spread", F.DIRECTIONAL_SPREADS, [M.TREND_DOWN, M.BREAKOUT], [M.TREND_UP, M.CHOPPY], "DEFINED_RISK", "Controlled bearish debit spread", 1.5))
        self._add(S("bull_put_spread", F.DIRECTIONAL_SPREADS, [M.TREND_UP, M.SIDEWAYS], [M.TREND_DOWN, M.EVENT_RISK], "DEFINED_RISK", "Bullish credit spread", 1.4))
        self._add(S("bear_call_spread", F.DIRECTIONAL_SPREADS, [M.TREND_DOWN, M.SIDEWAYS], [M.TREND_UP, M.EVENT_RISK], "DEFINED_RISK", "Bearish credit spread", 1.4))
        self._add(S("debit_spread_momentum", F.DIRECTIONAL_SPREADS, [M.TREND_UP, M.TREND_DOWN, M.BREAKOUT], [M.CHOPPY], "DEFINED_RISK", "Momentum-aligned directional debit spread", 1.6))
        self._add(S("ratio_spread", F.SKEW_RATIO, [M.SIDEWAYS, M.LOW_VOL], [M.EVENT_RISK, M.HIGH_VOL], "COMPLEX", "Skew-aware 1x2 structure", 1.5))
        self._add(S("backspread", F.SKEW_RATIO, [M.EVENT_RISK, M.BREAKOUT], [M.SIDEWAYS], "CONVEX", "Tail-risk convex payoff strategy", 1.7))
        self._add(S("calendar_spread", F.SKEW_RATIO, [M.SIDEWAYS, M.EVENT_RISK], [M.EXPIRY_GAMMA], "DEFINED_RISK", "Term-structure volatility spread", 1.3))
        self._add(S("oi_shift_breakout", F.MICROSTRUCTURE, [M.BREAKOUT, M.TREND_UP, M.TREND_DOWN], [M.CHOPPY], "SIGNAL", "OI unwinding/build-up breakout trade", 1.5))
        self._add(S("expiry_pinning", F.MICROSTRUCTURE, [M.EXPIRY_GAMMA, M.SIDEWAYS], [M.BREAKOUT, M.EVENT_RISK], "ADVANCED", "Max-pain/pinning behavior near expiry", 1.2))
        self._add(S("synthetic_future_arbitrage", F.ARBITRAGE, [M.SIDEWAYS, M.TREND_UP, M.TREND_DOWN], [M.HIGH_VOL], "ARBITRAGE", "Put-call parity/futures-options basis", 1.1))

    def all(self) -> List[StrategyProfile]:
        return list(self._profiles.values())

    def enabled(self, enabled_names: Iterable[str] | None, enabled_all: bool = True) -> List[StrategyProfile]:
        if enabled_all or not enabled_names:
            return self.all()
        names = set(enabled_names)
        return [p for p in self.all() if p.name in names]
