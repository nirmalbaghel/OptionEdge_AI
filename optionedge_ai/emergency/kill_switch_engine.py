from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List
from uuid import uuid4

from optionedge_ai.state_store.state_store import JsonStateStore


@dataclass(frozen=True)
class KillSwitchDecision:
    approved: bool
    kill_active: bool
    reason: str
    action: str
    event_id: str = field(default_factory=lambda: str(uuid4()))
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())
    metadata: Dict[str, Any] = field(default_factory=dict)


class KillSwitchEngine:
    """Central kill-switch authority.

    Every trading path should call assert_trading_allowed() before creating or
    sending orders. Once tripped, the state is persisted, so a process restart
    does not accidentally resume trading.
    """

    def __init__(self, state_store: JsonStateStore):
        self.state_store = state_store

    def trip(self, reason: str, source: str = "SYSTEM", metadata: Dict[str, Any] | None = None) -> KillSwitchDecision:
        def mutate(state):
            state.trading_enabled = False
            state.kill_switch_active = True
            state.kill_switch_reason = reason
            state.append_event("KILL_SWITCH", f"Kill switch tripped by {source}: {reason}", metadata or {})
        self.state_store.update(mutate)
        return KillSwitchDecision(False, True, reason, "TRIPPED", metadata={"source": source, **(metadata or {})})

    def clear(self, reason: str, source: str = "MANUAL", metadata: Dict[str, Any] | None = None) -> KillSwitchDecision:
        def mutate(state):
            state.trading_enabled = True
            state.kill_switch_active = False
            state.kill_switch_reason = ""
            state.append_event("KILL_SWITCH_CLEAR", f"Kill switch cleared by {source}: {reason}", metadata or {})
        self.state_store.update(mutate)
        return KillSwitchDecision(True, False, reason, "CLEARED", metadata={"source": source, **(metadata or {})})

    def pause_trading(self, reason: str, source: str = "MANUAL") -> KillSwitchDecision:
        def mutate(state):
            state.trading_enabled = False
            state.append_event("TRADING_PAUSED", f"Trading paused by {source}: {reason}")
        self.state_store.update(mutate)
        return KillSwitchDecision(False, self.state_store.load().kill_switch_active, reason, "PAUSED", metadata={"source": source})

    def resume_trading(self, reason: str, source: str = "MANUAL") -> KillSwitchDecision:
        state = self.state_store.load()
        if state.kill_switch_active:
            return KillSwitchDecision(False, True, state.kill_switch_reason or "Kill switch active", "RESUME_BLOCKED", metadata={"source": source})
        def mutate(s):
            s.trading_enabled = True
            s.append_event("TRADING_RESUMED", f"Trading resumed by {source}: {reason}")
        self.state_store.update(mutate)
        return KillSwitchDecision(True, False, reason, "RESUMED", metadata={"source": source})

    def assert_trading_allowed(self) -> KillSwitchDecision:
        state = self.state_store.load()
        if state.kill_switch_active:
            return KillSwitchDecision(False, True, state.kill_switch_reason or "Kill switch active", "BLOCK")
        if not state.trading_enabled:
            return KillSwitchDecision(False, False, "Trading paused", "BLOCK")
        return KillSwitchDecision(True, False, "Trading allowed", "ALLOW")
