from __future__ import annotations

from typing import Any, Dict, List
from .models import IntelligenceCheck
from .utils import clamp, enum_value, safe_float


class StrategyPlaybookEngine:
    """Market-condition playbook selector.

    It maps the current day/regime/liquidity/capital context to the strategy
    classes the system is allowed to prefer. It does not blindly force a trade;
    it blocks strategy/context mismatch and gives the dashboard a clear playbook.
    """

    BULLISH_DEFINED = {'bull_call_spread', 'bull_put_spread', 'debit_spread_momentum'}
    BEARISH_DEFINED = {'bear_put_spread', 'bear_call_spread', 'debit_spread_momentum'}
    RANGE_DEFINED = {'iron_condor', 'iron_fly', 'calendar_spread'}

    def evaluate(self, *, strategy_profile: Any, regime: Any = None, trend_day: Any = None,
                 lunch_context: Any = None, capital_check: Any = None, premium_quality: Any = None,
                 prediction: Dict[str, Any] | None = None, chain: Any = None) -> IntelligenceCheck:
        prediction = prediction or {}
        name = str(getattr(strategy_profile, 'name', strategy_profile or 'UNKNOWN'))
        regime_name = enum_value(getattr(regime, 'primary_regime', regime)).upper()
        trend_type = str((getattr(trend_day, 'metrics', {}) or {}).get('trend_day_type') or '').upper()
        lunch_type = str((getattr(lunch_context, 'metrics', {}) or {}).get('lunch_context') or '').upper()
        small_mode = bool((getattr(capital_check, 'metrics', {}) or {}).get('small_capital_mode') or (getattr(capital_check, 'metrics', {}) or {}).get('can_trade') is not None and 'SMALL_CAPITAL' in str((getattr(capital_check, 'metrics', {}) or {}).get('position_policy','')))
        liquidity = safe_float(getattr(chain, 'liquidity_score', 60), 60) if chain is not None else 60
        no_trade = str(prediction.get('no_trade_risk') or 'UNKNOWN').upper()
        fakeout = str(prediction.get('fakeout_risk') or 'UNKNOWN').upper()
        reasons: List[str] = []
        warnings: List[str] = []
        score = 78.0
        allowed: set[str]
        playbook = 'NORMAL_DEFINED_RISK'
        direction = 'NEUTRAL'
        if 'BULLISH' in trend_type or prediction.get('market_move_bias') == 'BULLISH':
            allowed = set(self.BULLISH_DEFINED); direction = 'BULLISH'; playbook = 'BULLISH_TREND_CONTINUATION'
        elif 'BEARISH' in trend_type or prediction.get('market_move_bias') == 'BEARISH':
            allowed = set(self.BEARISH_DEFINED); direction = 'BEARISH'; playbook = 'BEARISH_TREND_CONTINUATION'
        elif 'SIDEWAYS' in regime_name or 'RANGE' in trend_type:
            allowed = set(self.RANGE_DEFINED); playbook = 'RANGE_PREMIUM_DECAY_DEFINED_RISK'
        else:
            allowed = self.BULLISH_DEFINED | self.BEARISH_DEFINED | self.RANGE_DEFINED

        hard = False
        if liquidity < 45:
            hard = True; score = 30; reasons.append('Playbook block: liquidity is too weak for any small-capital setup.')
        if no_trade in {'HIGH','VERY_HIGH','EXTREME'} or fakeout in {'HIGH','VERY_HIGH','EXTREME'}:
            hard = True; score = min(score, 35); reasons.append('Playbook block: no-trade/fakeout risk is too high.')
        if small_mode and name not in allowed:
            score -= 16
            warnings.append(f'Small-capital playbook prefers {sorted(allowed)} in this market context.')
        if name not in allowed and (direction in {'BULLISH','BEARISH'} or 'RANGE' in playbook):
            hard = True; score = min(score, 48); reasons.append(f'Strategy {name} does not match the active playbook {playbook}.')
        if 'LUNCH' in lunch_type and 'HEALTHY' not in lunch_type and direction in {'BULLISH','BEARISH'}:
            score -= 10; warnings.append('Lunch period requires pullback/continuation confirmation before directional strategy.')
        metrics = {'active_playbook': playbook, 'direction': direction, 'allowed_strategies': sorted(allowed), 'strategy': name, 'regime': regime_name, 'trend_day_type': trend_type, 'lunch_context': lunch_type, 'small_capital_mode': small_mode, 'liquidity_score': liquidity}
        return IntelligenceCheck('strategy_playbook_engine', not hard, 'REJECT' if hard else 'ALLOW', round(clamp(score),2), 'BLOCK' if hard else ('WARN' if warnings else 'INFO'), reasons or [f'Active playbook {playbook} accepted strategy context.'], warnings, metrics)
