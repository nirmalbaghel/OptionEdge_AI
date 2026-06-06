from __future__ import annotations

from typing import Any, Dict, List


class ExitIntelligenceEngine:
    """Adds intelligent exit/invalidation rules to normal exit plans."""

    def enrich_exit_plan(self, exit_plan: Any, strategy_name: str, context: Dict[str, Any] | None = None) -> Any:
        context = context or {}
        if exit_plan is None:
            return None
        def _append(attr: str, rules: List[Dict[str, Any]]):
            current = list(getattr(exit_plan, attr, []) or [])
            existing = {str(x) for x in current}
            for rule in rules:
                if str(rule) not in existing:
                    current.append(rule)
            setattr(exit_plan, attr, current)
        _append("stop_rules", [
            {"type": "SOFT_INVALIDATION_EXIT", "trigger": "MTF_ALIGNMENT_BREAK", "action": "EXIT_OR_REDUCE"},
            {"type": "PREMIUM_DECAY_EXIT", "trigger": "THETA_DECAY_WITH_NO_MOMENTUM", "action": "EXIT"},
            {"type": "VOLATILITY_CRUSH_EXIT", "trigger": "IV_DROP_AFTER_ENTRY", "action": "EXIT"},
        ])
        _append("target_rules", [
            {"type": "PARTIAL_PROFIT", "at_r": 1.0, "book_pct": 50},
            {"type": "TRAIL_AFTER_FIRST_TARGET", "lock_r": 0.25},
        ])
        _append("time_rules", [
            {"type": "NO_MOMENTUM_TIME_STOP", "minutes": 20},
            {"type": "MARKET_CLOSE_SAFETY_EXIT", "time": "15:12"},
        ])
        _append("risk_rules", [
            {"type": "OPPOSITE_OI_SIGNAL_EXIT"},
            {"type": "SPREAD_WIDENING_EXIT"},
            {"type": "DATA_STALE_OR_BROKER_DESYNC_EXIT"},
        ])
        return exit_plan
