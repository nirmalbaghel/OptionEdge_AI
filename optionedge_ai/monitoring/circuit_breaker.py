from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Dict, List


@dataclass
class CircuitBreakerState:
    name: str
    open: bool = False
    opened_at: datetime | None = None
    reasons: List[str] = field(default_factory=list)


class CircuitBreaker:
    """Runtime circuit breaker for feed, broker and risk failures."""

    def __init__(self, cooldown_seconds: int = 60) -> None:
        self.cooldown = timedelta(seconds=cooldown_seconds)
        self._states: Dict[str, CircuitBreakerState] = {}

    def trip(self, name: str, reason: str) -> CircuitBreakerState:
        state = self._states.setdefault(name, CircuitBreakerState(name=name))
        state.open = True
        state.opened_at = datetime.now()
        if reason not in state.reasons:
            state.reasons.append(reason)
        return state

    def reset(self, name: str) -> None:
        self._states[name] = CircuitBreakerState(name=name)

    def is_open(self, name: str) -> bool:
        state = self._states.get(name)
        if not state or not state.open:
            return False
        if state.opened_at and datetime.now() - state.opened_at > self.cooldown:
            # remain conservative; do not auto-close after severe failures
            return True
        return True

    def summary(self) -> Dict[str, List[str]]:
        return {k: v.reasons for k, v in self._states.items() if v.open}
