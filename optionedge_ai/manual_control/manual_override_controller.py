from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional
from uuid import uuid4


@dataclass(frozen=True)
class ManualCommand:
    command_id: str
    command: str
    created_at: str
    reason: str = ""
    payload: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ManualControlResult:
    command_id: str
    command: str
    action: str
    reason: str
    payload: Dict[str, Any] = field(default_factory=dict)


class ManualOverrideController:
    """File-based manual command interface for simple/operator-driven deployments.

    Empty command files are treated as NOOP and never crash the trading loop.

    Valid command example:
    {
      "command": "PAUSE_TRADING",
      "reason": "operator pause before event",
      "payload": {}
    }
    """

    SUPPORTED = {
        "PAUSE_TRADING",
        "RESUME_TRADING",
        "KILL_SWITCH",
        "CLEAR_KILL_SWITCH",
        "FORCE_SQUARE_OFF",
        "CANCEL_ALL_ORDERS",
        "DISABLE_STRATEGY",
        "ENABLE_STRATEGY",
        "DISABLE_INSTRUMENT",
        "ENABLE_INSTRUMENT",
    }

    NOOP_COMMANDS = {"", "NOOP", "NONE", "NULL"}

    def __init__(
        self,
        command_path: str = "data/control/manual_command.json",
        audit_path: str = "data/control/manual_command_history.jsonl",
        invalid_dir: str = "data/control/invalid_commands",
    ):
        self.command_path = Path(command_path)
        self.audit_path = Path(audit_path)
        self.invalid_dir = Path(invalid_dir)
        self.command_path.parent.mkdir(parents=True, exist_ok=True)
        self.audit_path.parent.mkdir(parents=True, exist_ok=True)
        self.invalid_dir.mkdir(parents=True, exist_ok=True)

    def _audit(self, event: str, payload: Dict[str, Any]) -> None:
        record = {
            "timestamp": datetime.now().isoformat(),
            "event": event,
            **payload,
        }
        with self.audit_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, default=str, ensure_ascii=False) + "\n")

    def _quarantine_invalid(self, reason: str, raw_text: str) -> None:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        target = self.invalid_dir / f"manual_command_invalid_{stamp}.json"
        try:
            target.write_text(raw_text or "", encoding="utf-8")
        except Exception:
            pass
        try:
            self.command_path.unlink()
        except FileNotFoundError:
            pass
        self._audit("INVALID_MANUAL_COMMAND_QUARANTINED", {"reason": reason, "quarantine_path": str(target)})

    def read_pending(self) -> Optional[ManualCommand]:
        """Read a pending command.

        Returns None for missing, blank, empty, null, or NOOP command files.
        Invalid non-empty commands are quarantined and audited instead of raising,
        so the main PAPER/LIVE loop never crashes because of a malformed operator file.
        """
        if not self.command_path.exists():
            return None

        raw_text = self.command_path.read_text(encoding="utf-8").strip()
        if not raw_text:
            return None

        try:
            raw = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            self._quarantine_invalid(f"JSON_DECODE_ERROR: {exc}", raw_text)
            return None

        if raw is None:
            return None
        if not isinstance(raw, dict):
            self._quarantine_invalid("MANUAL_COMMAND_MUST_BE_JSON_OBJECT", raw_text)
            return None
        if not raw:
            # Common starter file: {} means no pending manual command.
            return None

        command = str(raw.get("command", "")).upper().strip()
        if command in self.NOOP_COMMANDS:
            return None

        if command not in self.SUPPORTED:
            self._quarantine_invalid(f"UNSUPPORTED_MANUAL_COMMAND: {command}", raw_text)
            return None

        return ManualCommand(
            command_id=str(raw.get("command_id") or uuid4()),
            command=command,
            created_at=str(raw.get("created_at") or datetime.now().isoformat()),
            reason=str(raw.get("reason") or "manual override"),
            payload=dict(raw.get("payload") or {}),
        )

    def acknowledge(self, command: ManualCommand, result: ManualControlResult) -> None:
        record = {
            "acknowledged_at": datetime.now().isoformat(),
            "event": "MANUAL_COMMAND_ACKNOWLEDGED",
            "command": command.__dict__,
            "result": result.__dict__,
        }
        with self.audit_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, default=str, ensure_ascii=False) + "\n")
        try:
            self.command_path.unlink()
        except FileNotFoundError:
            pass

    def create_command(self, command: str, reason: str = "", payload: Optional[Dict[str, Any]] = None) -> Path:
        normalized = command.upper().strip()
        if normalized not in self.SUPPORTED:
            raise ValueError(f"Unsupported manual command: {command}")
        self.command_path.write_text(
            json.dumps(
                {
                    "command_id": str(uuid4()),
                    "command": normalized,
                    "created_at": datetime.now().isoformat(),
                    "reason": reason,
                    "payload": payload or {},
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        return self.command_path
