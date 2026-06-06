from __future__ import annotations

from datetime import datetime, time
from typing import Any, Dict, List
from .models import IntelligenceCheck
from .utils import clamp, safe_float


class LiveExecutionSafetyV2:
    """Execution guardrail pack for PAPER/LIVE reliability.

    The engine is broker-agnostic and can be fed with open positions, recent
    trade summaries, daily P&L, and broker order-status snapshots. When data is
    missing, it records warnings instead of pretending safety is verified.
    """

    def __init__(self, settings: Any = None) -> None:
        self.settings = settings

    def _get(self, key: str, default: Any = None) -> Any:
        getter = getattr(self.settings, 'get', None)
        return getter(key, default) if callable(getter) else default

    def evaluate(self, *, instrument: str, strategy_name: str, mode: str | None = None,
                 portfolio_snapshot: Any = None, open_positions: Any = None, recent_trades: Any = None,
                 broker_status: Dict[str, Any] | None = None) -> IntelligenceCheck:
        mode_value = str(mode or '').upper()
        open_positions = list(open_positions or [])
        recent_trades = list(recent_trades or [])
        broker_status = broker_status or {}
        max_open = int(safe_float(self._get('execution_safety.max_open_positions', self._get('risk.max_open_positions', 2)), 2))
        max_daily_loss = abs(safe_float(self._get('execution_safety.max_daily_loss', self._get('live_readiness.max_daily_loss', 1500)), 1500))
        max_consecutive_losses = int(safe_float(self._get('execution_safety.max_consecutive_losses', 3), 3))
        cooldown_seconds = int(safe_float(self._get('execution_safety.same_symbol_cooldown_seconds', 300), 300))
        auto_squareoff = str(self._get('execution_safety.auto_squareoff_time', '15:15'))
        require_broker_ok = bool(self._get('execution_safety.require_broker_order_status_ok', mode_value == 'LIVE'))
        daily_pnl = safe_float(getattr(portfolio_snapshot, 'daily_pnl', self._get('execution_safety.current_daily_pnl', 0)), 0)
        reasons: List[str] = []
        warnings: List[str] = []
        score = 86.0
        hard = False
        same_symbol_open = [p for p in open_positions if str(getattr(p, 'instrument', getattr(p, 'symbol', ''))).upper() == instrument.upper()]
        if len(open_positions) >= max_open:
            hard = True; score = 25; reasons.append('Execution safety block: maximum open position limit reached.')
        if same_symbol_open:
            hard = True; score = min(score, 30); reasons.append('Execution safety block: same-symbol overlap/duplicate position is already open.')
        if daily_pnl <= -max_daily_loss:
            hard = True; score = min(score, 20); reasons.append('Execution safety block: daily loss lock is active.')
        loss_streak = 0
        for t in reversed(recent_trades):
            pnl = safe_float(t.get('net_pnl') if isinstance(t, dict) else getattr(t, 'net_pnl', 0), 0)
            if pnl < 0: loss_streak += 1
            else: break
        if loss_streak >= max_consecutive_losses:
            hard = True; score = min(score, 28); reasons.append('Execution safety block: maximum consecutive loss lock is active.')
        try:
            hh, mm = [int(x) for x in auto_squareoff.split(':')[:2]]
            if datetime.now().time() >= time(hh, mm):
                hard = True; score = min(score, 25); reasons.append('Execution safety block: auto square-off time has passed.')
        except Exception:
            warnings.append('Execution safety warning: invalid auto_squareoff_time format.')
        if require_broker_ok:
            if not broker_status:
                warnings.append('Broker order-status verification is configured but no broker status snapshot was supplied.')
                score -= 8
            elif str(broker_status.get('status','')).upper() not in {'OK','READY','CONNECTED'}:
                hard = True; score = min(score, 20); reasons.append('Execution safety block: broker status is not ready for execution.')
        metrics = {'mode': mode_value, 'max_open_positions': max_open, 'open_positions': len(open_positions), 'same_symbol_open_positions': len(same_symbol_open), 'daily_pnl': daily_pnl, 'daily_loss_limit': -max_daily_loss, 'loss_streak': loss_streak, 'cooldown_seconds': cooldown_seconds, 'auto_squareoff_time': auto_squareoff, 'broker_status': broker_status or 'NOT_SUPPLIED', 'require_broker_order_status_ok': require_broker_ok}
        return IntelligenceCheck('live_execution_safety_v2', not hard, 'REJECT' if hard else 'ALLOW', round(clamp(score),2), 'BLOCK' if hard else ('WARN' if warnings else 'INFO'), reasons or ['Execution safety v2 accepted.'], warnings, metrics)
