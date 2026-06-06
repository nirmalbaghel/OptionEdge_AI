from __future__ import annotations

from typing import Any, Dict, List

from optionedge_ai.contracts.enums import StrategyFamily
from .models import IntelligenceCheck
from .utils import clamp, enum_value, safe_float


class CapitalAwareStrategySelector:
    """Profit-focused capital discipline gate.

    This gate is intentionally strict in small-capital mode. It does not try to
    make every market tradable. It promotes survivable setups: defined risk,
    low quantity, liquid strikes, no naked selling, no averaging/revenge trades,
    and no trade when risk-to-capital is too high.
    """

    UNDEFINED_OR_COMPLEX_RISK = {"UNDEFINED_RISK", "COMPLEX", "DYNAMIC_HEDGE", "ARBITRAGE", "ADVANCED"}
    MARGIN_HEAVY_NAMES = {
        "delta_neutral_short_straddle", "delta_neutral_short_strangle",
        "synthetic_future_arbitrage", "gamma_scalping", "ratio_spread",
        "expiry_pinning",
    }
    SMALL_CAPITAL_FAVORED = {
        "bull_call_spread", "bear_put_spread", "bull_put_spread", "bear_call_spread",
        "debit_spread_momentum", "iron_condor", "iron_fly", "calendar_spread",
    }

    def __init__(self, settings: Any = None) -> None:
        self.settings = settings

    def _get(self, key: str, default: Any = None) -> Any:
        if self.settings is None:
            return default
        getter = getattr(self.settings, "get", None)
        if callable(getter):
            return getter(key, default)
        return default

    def evaluate(self, *, strategy_profile: Any, chain: Any = None, strike: Any = None, rr: Any = None,
                 portfolio_snapshot: Any = None, prediction: Dict[str, Any] | None = None,
                 mode: str | None = None) -> IntelligenceCheck:
        prediction = prediction or {}
        name = getattr(strategy_profile, "name", str(strategy_profile or "UNKNOWN"))
        family = enum_value(getattr(strategy_profile, "family", "UNKNOWN"))
        risk_type = str(getattr(strategy_profile, "risk_type", "UNKNOWN") or "UNKNOWN").upper()
        starting_capital = safe_float(self._get("capital.starting_capital", self._get("risk.simulated_capital", 50000)), 50000)
        available_capital = safe_float(getattr(portfolio_snapshot, "available_capital", 0) or self._get("capital.available_capital", starting_capital), starting_capital)
        max_capital_pct = safe_float(self._get("capital.max_capital_per_trade_pct", 10), 10)
        max_risk_pct = safe_float(self._get("capital.max_risk_per_trade_pct", 1), 1)
        small_capital_threshold = safe_float(self._get("capital.small_capital_threshold", 75000), 75000)
        small_capital_mode = bool(self._get("capital.small_capital_mode", False)) or starting_capital <= small_capital_threshold
        liquidity = safe_float(getattr(chain, "liquidity_score", 55), 55) if chain is not None else 55
        spread = safe_float(getattr(chain, "spread_score", 55), 55) if chain is not None else 55
        oi = safe_float(getattr(chain, "oi_score", 55), 55) if chain is not None else 55
        fakeout = str(prediction.get("fakeout_risk") or "UNKNOWN").upper()
        premium_decay = str(prediction.get("premium_decay_risk") or "UNKNOWN").upper()
        no_trade_risk = str(prediction.get("no_trade_risk") or "UNKNOWN").upper()
        reasons: List[str] = []
        warnings: List[str] = []
        metrics: Dict[str, Any] = {
            "small_capital_mode": small_capital_mode,
            "configured_capital": round(starting_capital, 2),
            "available_capital": round(available_capital, 2),
            "max_capital_per_trade_pct": round(max_capital_pct, 2),
            "max_risk_per_trade_pct": round(max_risk_pct, 2),
            "strategy": name,
            "risk_type": risk_type,
            "family": family,
            "liquidity_score": round(liquidity, 2),
            "spread_score": round(spread, 2),
            "oi_score": round(oi, 2),
        }
        score = 76.0
        hard = False
        action = "ALLOW"

        if liquidity < 45 or spread < 45:
            hard = True
            score -= 35
            reasons.append("Small-capital trade blocked because option liquidity or bid-ask spread is not safe enough.")
        elif liquidity < 58 or spread < 58:
            score -= 12
            warnings.append("Small-capital setup has only moderate liquidity/spread quality; prefer smaller size or wait.")

        if small_capital_mode:
            if risk_type in self.UNDEFINED_OR_COMPLEX_RISK or name in self.MARGIN_HEAVY_NAMES:
                hard = True
                score = min(score, 38)
                reasons.append("Small-capital mode blocks undefined-risk, complex, dynamic-hedge, arbitrage, and margin-heavy strategies.")
            if name not in self.SMALL_CAPITAL_FAVORED:
                score -= 8
                warnings.append("Strategy is not a preferred small-capital setup; defined-risk spreads are preferred.")
            if family == StrategyFamily.VOLATILITY_SELLING.value and "iron" not in name and "spread" not in name:
                hard = True
                score = min(score, 35)
                reasons.append("Small-capital mode blocks naked or effectively naked option selling.")
            if no_trade_risk in {"HIGH", "VERY_HIGH", "EXTREME"} or fakeout in {"HIGH", "VERY_HIGH", "EXTREME"}:
                hard = True
                score = min(score, 42)
                reasons.append("Small-capital mode blocks trades when fakeout/no-trade risk is high.")

        # Capital-at-risk estimate once RR/strike exists.
        max_loss = None
        if rr is not None:
            max_loss = getattr(rr, "max_loss", None)
            if max_loss is not None:
                max_loss = abs(safe_float(max_loss, 0))
                allowed_risk = starting_capital * max_risk_pct / 100.0
                allowed_capital = starting_capital * max_capital_pct / 100.0
                metrics.update({
                    "estimated_max_loss": round(max_loss, 2),
                    "allowed_risk_amount": round(allowed_risk, 2),
                    "allowed_capital_per_trade": round(allowed_capital, 2),
                    "risk_to_capital_pct": round((max_loss / starting_capital * 100.0) if starting_capital else 0.0, 4),
                })
                if max_loss > allowed_risk:
                    hard = True
                    score = min(score, 40)
                    reasons.append("Trade blocked because estimated max loss is too high for configured capital.")
                elif max_loss > allowed_risk * 0.75:
                    score -= 8
                    warnings.append("Estimated max loss is close to the allowed small-capital risk limit.")

        if strike is not None:
            legs = list(getattr(strike, "legs", []) or [])
            metrics["leg_count"] = len(legs)
            buy_legs = [l for l in legs if str(getattr(getattr(l, "transaction", ""), "value", getattr(l, "transaction", ""))).upper() == "BUY"]
            sell_legs = [l for l in legs if str(getattr(getattr(l, "transaction", ""), "value", getattr(l, "transaction", ""))).upper() == "SELL"]
            if small_capital_mode and sell_legs and not buy_legs:
                hard = True
                score = min(score, 30)
                reasons.append("Small-capital mode blocks naked sell-leg structures.")
            strikes = [safe_float(getattr(l, "strike", 0), 0) for l in legs]
            if len(strikes) >= 2:
                width = max(strikes) - min(strikes)
                metrics["spread_width"] = round(width, 2)
                spot = safe_float(getattr(chain, "spot_price", 0) if chain is not None else 0, 0)
                if small_capital_mode and spot > 0 and width / spot * 100 > 2.0:
                    hard = True
                    score = min(score, 45)
                    reasons.append("Small-capital mode blocks wide-leg structures because capital at risk can become too large.")

        if premium_decay in {"HIGH", "EXTREME"} and any(x in name for x in ("call", "put", "debit", "long")):
            score -= 10
            warnings.append("Avoid expensive option buying unless momentum confirmation is strong.")

        score = clamp(score)
        approved = not hard
        if not approved:
            action = "REJECT"
        elif small_capital_mode and score < 72:
            action = "ALLOW_REDUCED_SIZE"
            warnings.append("Small-capital mode permits this only with minimum quantity and strict stop/exit discipline.")
        metrics["recommended_max_lots"] = 1 if small_capital_mode else int(self._get("risk.max_lots_per_trade", 1) or 1)
        metrics["position_rule"] = "DEFINED_RISK_LOW_QUANTITY_ONLY" if small_capital_mode else "STANDARD_CAPITAL_DISCIPLINE"
        return IntelligenceCheck(
            name="capital_aware_strategy_selector",
            approved=approved,
            action=action,
            score=round(score, 2),
            severity="BLOCK" if hard else ("WARN" if warnings else "INFO"),
            reasons=reasons or ["Capital-aware strategy selection accepted."],
            warnings=warnings,
            metrics=metrics,
        )
