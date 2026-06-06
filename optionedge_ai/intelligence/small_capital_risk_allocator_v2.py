from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List

from .models import IntelligenceCheck
from .utils import clamp, safe_float, enum_value


@dataclass(frozen=True)
class SmallCapitalRiskPlan:
    can_trade: bool
    reason: str
    max_lots: int
    max_loss_allowed: float
    capital_required_cap: float
    position_policy: str
    sizing_multiplier: float
    stop_policy: str
    strategy_preference: str
    notes: List[str]

    def to_dict(self) -> Dict[str, Any]:
        return dict(self.__dict__)


class SmallCapitalRiskAllocatorV2:
    """Small-capital profit discipline for options.

    This engine is not a broker margin calculator. It is a protective allocation
    layer that answers the practical questions before execution: can this account
    afford the idea, how many lots are allowed, what setup class is acceptable,
    and should the setup be skipped even if the signal is directionally right.
    """

    UNDEFINED_RISK = {"UNDEFINED_RISK", "COMPLEX", "DYNAMIC_HEDGE", "ARBITRAGE", "ADVANCED"}
    HARD_BLOCK_NAMES = {
        "delta_neutral_short_straddle", "delta_neutral_short_strangle", "gamma_scalping",
        "synthetic_future_arbitrage", "ratio_spread", "expiry_pinning", "vrp_harvesting",
    }
    PREFERRED_DEFINED_RISK = {
        "bull_call_spread", "bear_put_spread", "bull_put_spread", "bear_call_spread",
        "debit_spread_momentum", "calendar_spread", "iron_condor", "iron_fly",
    }

    def __init__(self, settings: Any = None) -> None:
        self.settings = settings

    def _get(self, key: str, default: Any = None) -> Any:
        getter = getattr(self.settings, 'get', None)
        return getter(key, default) if callable(getter) else default

    def evaluate(self, *, strategy_profile: Any, strike: Any = None, rr: Any = None,
                 portfolio_snapshot: Any = None, chain: Any = None, prediction: Dict[str, Any] | None = None,
                 mode: str | None = None, day_context: Dict[str, Any] | None = None) -> IntelligenceCheck:
        prediction = prediction or {}
        day_context = day_context or {}
        name = str(getattr(strategy_profile, 'name', strategy_profile or 'UNKNOWN'))
        risk_type = str(getattr(strategy_profile, 'risk_type', 'UNKNOWN') or 'UNKNOWN').upper()
        family = enum_value(getattr(strategy_profile, 'family', 'UNKNOWN'))
        capital = safe_float(self._get('capital.starting_capital', self._get('risk.simulated_capital', 50000)), 50000)
        small_threshold = safe_float(self._get('capital.small_capital_threshold', 75000), 75000)
        small_mode = bool(self._get('capital.small_capital_mode', False)) or capital <= small_threshold
        max_risk_pct = safe_float(self._get('capital.small_capital.max_risk_per_trade_pct', self._get('capital.max_risk_per_trade_pct', 1.0)), 1.0)
        max_capital_pct = safe_float(self._get('capital.small_capital.max_capital_per_trade_pct', self._get('capital.max_capital_per_trade_pct', 8.0)), 8.0)
        daily_trade_limit = int(safe_float(self._get('capital.small_capital.max_trades_per_day', 2), 2))
        max_lots = int(safe_float(self._get('capital.small_capital.max_lots', 1), 1))
        liquidity = safe_float(getattr(chain, 'liquidity_score', 60), 60) if chain is not None else 60
        spread = safe_float(getattr(chain, 'spread_score', 60), 60) if chain is not None else 60
        oi = safe_float(getattr(chain, 'oi_score', 60), 60) if chain is not None else 60
        no_trade_risk = str(prediction.get('no_trade_risk') or 'UNKNOWN').upper()
        fakeout = str(prediction.get('fakeout_risk') or 'UNKNOWN').upper()
        premium_decay = str(prediction.get('premium_decay_risk') or 'UNKNOWN').upper()
        trend_day = str(day_context.get('trend_day_type') or day_context.get('day_type') or '').upper()
        strong_trend = 'STRONG' in trend_day and ('BULLISH' in trend_day or 'BEARISH' in trend_day)
        reasons: List[str] = []
        warnings: List[str] = []
        score = 82.0
        hard = False

        max_loss_allowed = capital * max_risk_pct / 100.0
        capital_required_cap = capital * max_capital_pct / 100.0
        estimated_max_loss = 0.0
        if rr is not None:
            estimated_max_loss = abs(safe_float(getattr(rr, 'max_loss', 0), 0))
            if estimated_max_loss and estimated_max_loss > max_loss_allowed:
                hard = True; score = min(score, 35)
                reasons.append('Small-capital block: estimated max loss is above the configured per-trade risk budget.')
            elif estimated_max_loss and estimated_max_loss > max_loss_allowed * 0.75:
                score -= 10; warnings.append('Estimated max loss is close to the small-capital risk budget; use minimum quantity only.')

        if small_mode:
            if risk_type in self.UNDEFINED_RISK or name in self.HARD_BLOCK_NAMES:
                hard = True; score = min(score, 28)
                reasons.append('Small-capital block: undefined-risk, margin-heavy, dynamic-hedge, or complex strategies are not allowed.')
            if name not in self.PREFERRED_DEFINED_RISK:
                score -= 12; warnings.append('Strategy is not in the preferred small-capital defined-risk playbook.')
            if liquidity < 52 or spread < 52 or oi < 45:
                hard = True; score = min(score, 40)
                reasons.append('Small-capital block: liquidity, OI, or bid-ask spread quality is too weak.')
            elif liquidity < 62 or spread < 62:
                score -= 8; warnings.append('Liquidity/spread is only moderate; wait for a better strike or reduce size.')
            if fakeout in {'HIGH','VERY_HIGH','EXTREME'} or no_trade_risk in {'HIGH','VERY_HIGH','EXTREME'}:
                hard = True; score = min(score, 38)
                reasons.append('Small-capital block: fakeout/no-trade risk is too high for limited capital.')
            if premium_decay in {'HIGH','EXTREME'} and any(k in name for k in ('call','put','debit')) and not strong_trend:
                hard = True; score = min(score, 42)
                reasons.append('Small-capital block: expensive option buying is not allowed without strong momentum confirmation.')
            legs = list(getattr(strike, 'legs', []) or []) if strike is not None else []
            sell_legs = [l for l in legs if enum_value(getattr(l, 'transaction', '')).upper() == 'SELL']
            buy_legs = [l for l in legs if enum_value(getattr(l, 'transaction', '')).upper() == 'BUY']
            if sell_legs and not buy_legs:
                hard = True; score = min(score, 25)
                reasons.append('Small-capital block: naked selling is disabled.')
            strikes = [safe_float(getattr(l, 'strike', 0), 0) for l in legs]
            if len(strikes) >= 2:
                width = max(strikes) - min(strikes)
                metrics_width = width
                spot = safe_float(getattr(chain, 'spot_price', 0) if chain is not None else 0, 0)
                if spot and width / spot * 100.0 > 1.8:
                    hard = True; score = min(score, 45)
                    reasons.append('Small-capital block: spread width is too large for this account size.')
            else:
                metrics_width = 0.0
        else:
            metrics_width = 0.0

        action = 'REJECT' if hard else ('ALLOW_REDUCED_SIZE' if small_mode else 'ALLOW')
        policy = 'SMALL_CAPITAL_DEFINED_RISK_ONLY' if small_mode else 'STANDARD_RISK_ALLOCATION'
        plan = SmallCapitalRiskPlan(
            can_trade=not hard,
            reason=(reasons[0] if reasons else 'Small-capital allocation accepted.'),
            max_lots=max(1, max_lots if small_mode else int(safe_float(self._get('risk.max_lots_per_trade', 1), 1))),
            max_loss_allowed=round(max_loss_allowed, 2),
            capital_required_cap=round(capital_required_cap, 2),
            position_policy=policy,
            sizing_multiplier=0.45 if small_mode else 1.0,
            stop_policy='HARD_STOP_NO_AVERAGING_NO_REVENGE_REENTRY' if small_mode else 'STANDARD_STOP_POLICY',
            strategy_preference='DEFINED_RISK_SPREADS_ONLY' if small_mode else 'ALL_RISK_APPROVED_STRATEGIES',
            notes=warnings,
        )
        metrics = plan.to_dict()
        metrics.update({
            'capital': round(capital, 2), 'small_capital_mode': small_mode,
            'max_risk_pct': max_risk_pct, 'max_capital_pct': max_capital_pct,
            'daily_trade_limit': daily_trade_limit, 'estimated_max_loss': round(estimated_max_loss, 2),
            'liquidity_score': round(liquidity,2), 'spread_score': round(spread,2), 'oi_score': round(oi,2),
            'strategy': name, 'risk_type': risk_type, 'family': family, 'spread_width': round(metrics_width,2),
        })
        return IntelligenceCheck('small_capital_risk_allocator_v2', not hard, action, round(clamp(score), 2), 'BLOCK' if hard else ('WARN' if warnings else 'INFO'), reasons or ['Small-capital risk allocation accepted.'], warnings, metrics)
