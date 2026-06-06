from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, asdict, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
from uuid import uuid4

STATE_SCHEMA_VERSION = "5.0.0"


@dataclass
class StateEvent:
    event_id: str
    timestamp: str
    category: str
    message: str
    payload: Dict[str, Any] = field(default_factory=dict)


@dataclass
class RuntimeState:
    """Crash-safe runtime checkpoint.

    This file is intentionally compact and JSON-based so the system can restore
    after restart even before a database is introduced. Every write is atomic:
    data is written to a temp file and then swapped into place using os.replace.
    """

    schema_version: str = STATE_SCHEMA_VERSION
    generated_at: str = field(default_factory=lambda: datetime.now().isoformat())
    trading_enabled: bool = True
    kill_switch_active: bool = False
    kill_switch_reason: str = ""
    mode: str = "PAPER"
    last_decision_id: str = ""
    open_trade_ids: List[str] = field(default_factory=list)
    pending_order_ids: List[str] = field(default_factory=list)
    broker_position_signature: str = ""
    last_recovery_status: str = "NOT_RUN"
    events: List[StateEvent] = field(default_factory=list)

    def append_event(self, category: str, message: str, payload: Optional[Dict[str, Any]] = None) -> None:
        self.generated_at = datetime.now().isoformat()
        self.events.append(StateEvent(
            event_id=str(uuid4()), timestamp=datetime.now().isoformat(),
            category=category, message=message, payload=payload or {}
        ))
        # Keep the state file bounded.
        self.events = self.events[-500:]


class JsonStateStore:
    """Atomic JSON state store used by manual controls, recovery and kill-switch."""

    def __init__(self, path: str = "data/state/runtime_state.json"):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def load(self) -> RuntimeState:
        if not self.path.exists():
            state = RuntimeState()
            self.save(state)
            return state
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            events = [StateEvent(**e) for e in raw.get("events", [])]
            raw["events"] = events
            return RuntimeState(**raw)
        except Exception as exc:
            quarantine = self.path.with_suffix(f".corrupt.{int(datetime.now().timestamp())}.json")
            try:
                self.path.replace(quarantine)
            except Exception:
                pass
            state = RuntimeState(trading_enabled=False, kill_switch_active=True, kill_switch_reason=f"State corruption: {exc!r}")
            state.append_event("STATE_CORRUPTION", "Runtime state was corrupt and quarantined", {"quarantine": str(quarantine), "error": repr(exc)})
            self.save(state)
            return state

    def save(self, state: RuntimeState) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = asdict(state)
        fd, tmp_name = tempfile.mkstemp(prefix=self.path.name, suffix=".tmp", dir=str(self.path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2, default=str)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_name, self.path)
        finally:
            if os.path.exists(tmp_name):
                try:
                    os.remove(tmp_name)
                except Exception:
                    pass

    def update(self, mutator) -> RuntimeState:
        state = self.load()
        mutator(state)
        self.save(state)
        return state
