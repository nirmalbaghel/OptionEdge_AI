from __future__ import annotations

import json
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List

from .models import first, instrument_of, safe_int


@dataclass(frozen=True)
class DashboardCommandResult:
    command_id: str
    command: str
    status: str
    symbol: str
    message: str
    next_action: str
    requires_manual_broker_confirmation: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class DashboardActionCommandGateway:
    """Safe dashboard action gateway.

    It intentionally records requested actions as command intents. Destructive
    broker actions remain gated by the execution layer and manual confirmation.
    """

    SAFE_COMMANDS = {
        "FORCE_BROKER_SYNC",
        "PAUSE_NEW_TRADES",
        "CANCEL_PENDING_APPROVALS",
        "SWITCH_TO_PAPER",
        "EXPORT_CURRENT_SYMBOL_REPORT",
        "REQUEST_DETAILS",
        "MUTE_SETUP",
        "APPROVE_LEARNING_PROPOSAL",
        "REJECT_LEARNING_PROPOSAL",
        "SQUARE_OFF_REQUEST",
    }

    def __init__(self, state_path: str | Path = "data/state/dashboard_action_commands.jsonl"):
        self.state_path = Path(state_path)

    def submit(self, command: str, symbol: str = "NIFTY", payload: Dict[str, Any] | None = None) -> Dict[str, Any]:
        cmd = str(command or "").upper().strip()
        if cmd not in self.SAFE_COMMANDS:
            return DashboardCommandResult("", cmd, "REJECTED", symbol, "Unsupported dashboard command.", "Use a supported safety command.").to_dict()
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        command_id = f"CMD-{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}"
        record = {
            "command_id": command_id,
            "command": cmd,
            "symbol": str(symbol or "NIFTY").upper(),
            "payload": payload or {},
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "status": "RECORDED",
        }
        with self.state_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
        msg = self._message(cmd)
        return DashboardCommandResult(command_id, cmd, "RECORDED", record["symbol"], msg, "Execution layer must consume and confirm this command before live broker action.").to_dict()

    def recent(self, limit: int = 50) -> List[Dict[str, Any]]:
        if not self.state_path.exists():
            return []
        rows = []
        for line in self.state_path.read_text(encoding="utf-8").splitlines()[-limit:]:
            try:
                rows.append(json.loads(line))
            except Exception:
                continue
        return rows

    def _message(self, cmd: str) -> str:
        return {
            "FORCE_BROKER_SYNC": "Broker sync command recorded.",
            "PAUSE_NEW_TRADES": "New-trade pause command recorded.",
            "CANCEL_PENDING_APPROVALS": "Pending approval cancellation command recorded.",
            "SWITCH_TO_PAPER": "Switch-to-paper command recorded.",
            "EXPORT_CURRENT_SYMBOL_REPORT": "Current-symbol report export requested.",
            "REQUEST_DETAILS": "More details requested.",
            "MUTE_SETUP": "Setup mute command recorded.",
            "APPROVE_LEARNING_PROPOSAL": "Learning proposal approval recorded.",
            "REJECT_LEARNING_PROPOSAL": "Learning proposal rejection recorded.",
            "SQUARE_OFF_REQUEST": "Square-off request recorded; manual broker confirmation required.",
        }.get(cmd, "Command recorded.")


class MuteSetupStore:
    def __init__(self, path: str | Path = "data/state/muted_setups.json"):
        self.path = Path(path)

    def mute(self, setup_key: str, symbol: str, reason: str = "User rejected and muted setup", minutes: int = 60) -> Dict[str, Any]:
        rows = self._load()
        expiry = datetime.now() + timedelta(minutes=max(1, safe_int(minutes, 60)))
        rec = {"setup_key": setup_key, "symbol": symbol.upper(), "reason": reason, "muted_until": expiry.isoformat(timespec="seconds"), "created_at": datetime.now().isoformat(timespec="seconds")}
        rows = [r for r in rows if not (r.get("setup_key") == setup_key and r.get("symbol") == symbol.upper())]
        rows.append(rec)
        self._save(rows)
        return rec

    def active(self, symbol: str = "ALL") -> List[Dict[str, Any]]:
        now = datetime.now()
        out = []
        for r in self._load():
            try:
                exp = datetime.fromisoformat(str(r.get("muted_until")))
            except Exception:
                continue
            if exp > now and (symbol.upper() == "ALL" or r.get("symbol") == symbol.upper()):
                out.append(r)
        return out

    def _load(self) -> List[Dict[str, Any]]:
        if not self.path.exists():
            return []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def _save(self, rows: List[Dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
