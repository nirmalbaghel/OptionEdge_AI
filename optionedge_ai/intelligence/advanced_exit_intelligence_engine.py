from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time
from typing import Any, Dict, List
from .utils import safe_float
from .spread_value_exit_truth_engine import SpreadValueExitTruthEngine


@dataclass(frozen=True)
class ExitActionPlan:
    action: str
    reason: str
    exit_qty_pct: float
    trail_stop: float | None
    target: float | None
    protect_profit: bool
    urgency: str
    notes: List[str]

    def to_dict(self) -> Dict[str, Any]:
        return dict(self.__dict__)


class AdvancedExitIntelligenceEngine:
    """Professional exit logic: profit protection, partial exits, trailing stop,
    structure exits, VWAP break, premium decay, and time-based exits.
    """

    def __init__(self, settings: Any = None) -> None:
        self.settings = settings
        self.spread_value_truth = SpreadValueExitTruthEngine(settings)

    def _get(self, key: str, default: Any = None) -> Any:
        getter = getattr(self.settings, 'get', None)
        return getter(key, default) if callable(getter) else default

    def evaluate_position(self, *, position: Dict[str, Any], market_context: Dict[str, Any] | None = None,
                          premium_context: Dict[str, Any] | None = None, candles: List[Dict[str, Any]] | None = None) -> ExitActionPlan:
        market_context = market_context or {}; premium_context = premium_context or {}; candles = candles or []
        pnl = safe_float(position.get('unrealized_pnl') or position.get('net_pnl'), 0)
        entry = safe_float(position.get('avg_entry') or position.get('entry_price'), 0)
        current = safe_float(position.get('current_price') or position.get('ltp'), entry)
        direction = str(position.get('direction') or position.get('side') or 'LONG').upper()
        qty_remaining = safe_float(position.get('remaining_qty') or position.get('qty'), 0)
        profit_lock_trigger = safe_float(self._get('exit_intelligence.profit_lock_trigger', 1000), 1000)
        partial_trigger = safe_float(self._get('exit_intelligence.partial_profit_trigger', 1500), 1500)
        trail_pct = safe_float(self._get('exit_intelligence.trailing_stop_pct', 0.28), 0.28)
        time_exit = str(self._get('exit_intelligence.squareoff_review_time', '15:05'))
        notes: List[str] = []
        action = 'HOLD'; exit_pct = 0.0; urgency = 'LOW'; protect = False
        # Phase 1E: evaluate true executable spread-value truth before the
        # legacy LTP/current_spread fallback logic.  This preserves existing
        # behavior for safe positions, but prevents passive HOLD when true
        # multi-leg liquidation value has collapsed or fill/protection truth is
        # unsafe.
        exit_truth = self.spread_value_truth.evaluate(
            position=position, market_context=market_context, premium_context=premium_context
        )
        position['spread_value_exit_truth'] = exit_truth.to_dict() if isinstance(position, dict) else exit_truth.to_dict()
        if exit_truth.exit_truth_state != 'HOLD_SAFE':
            # Keep historical action names for existing dashboard/tests where
            # they already exist, while exposing the institutional state in the
            # truth payload.
            if exit_truth.exit_truth_state == 'EXIT_CRITICAL_COLLAPSE':
                action = 'EXIT_SPREAD_COLLAPSE'
            elif exit_truth.exit_truth_state == 'EXIT_SPREAD_STOP':
                action = 'EXIT_SPREAD_STOP_LOSS'
            else:
                action = exit_truth.exit_truth_state
            exit_pct = exit_truth.exit_qty_pct
            urgency = exit_truth.urgency
            protect = True
            notes.append(exit_truth.exit_reason)
        target = safe_float(position.get('target'), 0) or None
        sl = safe_float(position.get('stop_loss'), 0) or None
        trail = None
        if action == 'HOLD' and pnl >= partial_trigger and qty_remaining > 0:
            action = 'PARTIAL_EXIT_AND_TRAIL'; exit_pct = 50.0; urgency = 'MEDIUM'; protect = True
            notes.append('Profit target reached; book partial profit and trail remaining quantity.')
        elif action == 'HOLD' and pnl >= profit_lock_trigger:
            action = 'PROTECT_PROFIT_TRAIL'; exit_pct = 0.0; urgency = 'MEDIUM'; protect = True
            notes.append('Profit protection mode active; trail stop to protect open gains.')
        if entry and current:
            if direction in {'LONG','BUY','BULLISH'}:
                trail = round(max(sl or 0, current * (1 - trail_pct)), 2)
            else:
                trail = round(min(sl or current * 9, current * (1 + trail_pct)), 2)
        # v11.28.25 incident hardening: debit/vertical spreads must not keep
        # returning HOLD after the spread value collapses. This is independent of
        # rupee P&L sign; it protects against same-day theta/premium decay where
        # a spread can fall from 15.72 to 0.05 before a normal indicator exit fires.
        strategy = str(position.get('strategy') or position.get('selected_strategy') or position.get('strategy_name') or '').lower()
        entry_spread = safe_float(position.get('entry_spread_value') or position.get('entry_price') or position.get('avg_entry'), entry)
        current_spread = safe_float(position.get('current_spread_value') or position.get('current_price') or position.get('ltp'), current)
        spread_stop_loss_pct = safe_float(self._get('exit_intelligence.spread_stop_loss_pct', 0.40), 0.40)
        spread_collapse_exit_pct = safe_float(self._get('exit_intelligence.spread_collapse_exit_pct', 0.80), 0.80)
        debit_like = any(x in strategy for x in ('bull_call', 'bear_put', 'debit', 'long_call_spread', 'long_put_spread')) or (entry_spread > 0 and current_spread >= 0)
        if action == 'HOLD' and debit_like and entry_spread > 0:
            loss_pct = max(0.0, (entry_spread - current_spread) / entry_spread)
            value_ratio = current_spread / entry_spread if entry_spread else 1.0
            if loss_pct >= spread_collapse_exit_pct or value_ratio <= max(0.0, 1.0 - spread_collapse_exit_pct):
                action = 'EXIT_SPREAD_COLLAPSE'
                exit_pct = 100.0; urgency = 'CRITICAL'; protect = True
                notes.append(f'Debit spread collapsed {round(loss_pct*100, 2)}% from entry; exit/stop-out required, HOLD is not allowed.')
            elif loss_pct >= spread_stop_loss_pct:
                action = 'EXIT_SPREAD_STOP_LOSS'
                exit_pct = 100.0; urgency = 'HIGH'; protect = True
                notes.append(f'Debit spread stop-loss hit: spread down {round(loss_pct*100, 2)}% from entry.')

        decay = str(premium_context.get('premium_decay_risk') or position.get('premium_decay_risk') or '').upper()
        if decay in {'HIGH','EXTREME'}:
            if action == 'HOLD':
                action = 'EXIT_DECAY_RISK' if pnl <= 0 else 'REDUCE_DECAY_RISK'
            exit_pct = max(exit_pct, 100.0 if pnl <= 0 else 50.0); urgency = 'HIGH' if urgency == 'LOW' else urgency; protect = True
            notes.append('Premium decay risk is high; reduce or exit exposure instead of passive HOLD.')
        if market_context.get('structure_break') or market_context.get('vwap_break_against_position'):
            action = 'EXIT_STRUCTURE_BREAK'; exit_pct = 100.0; urgency = 'HIGH'; protect = True
            notes.append('Market structure/VWAP broke against the position.')
        try:
            hh, mm = [int(x) for x in time_exit.split(':')[:2]]
            if datetime.now().time() >= time(hh, mm):
                action = 'TIME_BASED_EXIT_REVIEW' if action == 'HOLD' else action
                exit_pct = max(exit_pct, 50.0)
                if urgency not in {'CRITICAL', 'HIGH'}:
                    urgency = 'MEDIUM'
                notes.append('Square-off review time reached; reduce intraday risk.')
        except Exception:
            pass
        return ExitActionPlan(action=action, reason=notes[0] if notes else 'Position can continue with existing exit plan.', exit_qty_pct=exit_pct, trail_stop=trail, target=target, protect_profit=protect, urgency=urgency, notes=notes)

    def enrich_exit_plan(self, exit_plan: Any, strategy_name: str, context: Dict[str, Any] | None = None) -> Any:
        context = context or {}
        try:
            setattr(exit_plan, 'partial_profit_rule', 'Book 50% at first objective or when profit-protection trigger is reached.')
            setattr(exit_plan, 'trailing_stop_rule', 'Trail remaining position behind structure/VWAP or premium swing low/high.')
            setattr(exit_plan, 'profit_protection_mode', True)
            setattr(exit_plan, 'premium_decay_exit_rule', 'Exit/reduce if premium decay risk becomes HIGH; for debit spreads, trigger spread-value SL even when P&L is negative.')
            setattr(exit_plan, 'spread_value_stop_rule', 'Debit spreads: exit at configured spread_stop_loss_pct or immediately on spread collapse; HOLD is not permitted after collapse.')
            setattr(exit_plan, 'time_exit_rule', 'Review and reduce after 15:05; square off before broker cut-off.')
        except Exception:
            pass
        return exit_plan
