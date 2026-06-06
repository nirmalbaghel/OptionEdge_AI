"""Read-only audit viewers for dashboard admin UX.

This module only reads local JSONL audit files written by Phase 5 helpers. It
never calls broker/Kite, never starts runtime processes, and never returns full
secrets. It is safe for admin-dashboard rendering and tests.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .safe_config_writer import mask_secret

_SECRET_HINTS = ("token", "secret", "password", "access", "api_key", "chat_id")


def _looks_sensitive(key: str) -> bool:
    lower = key.lower()
    return any(hint in lower for hint in _SECRET_HINTS)


def sanitize_audit_value(key: str, value: Any) -> Any:
    """Return an audit-safe value for rendering/log inspection."""

    if isinstance(value, dict):
        return {str(k): sanitize_audit_value(str(k), v) for k, v in value.items()}
    if isinstance(value, list):
        return [sanitize_audit_value(key, item) for item in value]
    if _looks_sensitive(key):
        return mask_secret(value)
    return value


def read_jsonl_events(path: str | Path | None, limit: int = 50) -> list[dict[str, Any]]:
    """Read a JSONL file safely and return newest rows first.

    Missing files return an empty list; invalid lines are represented as
    parse-error rows rather than raising during dashboard rendering.
    """

    if not path:
        return []
    p = Path(path)
    if not p.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line_no, line in enumerate(p.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            raw = json.loads(line)
            if isinstance(raw, dict):
                rows.append({str(k): sanitize_audit_value(str(k), v) for k, v in raw.items()})
        except json.JSONDecodeError:
            rows.append({"event": "JSONL_PARSE_ERROR", "line_no": line_no, "status": "UNREADABLE"})
    return rows[-max(0, int(limit)) :][::-1]


def session_audit_rows(path: str | Path | None, limit: int = 25) -> list[dict[str, Any]]:
    """Return session audit rows normalized for admin UI tables."""

    rows: list[dict[str, Any]] = []
    for event in read_jsonl_events(path, limit=limit):
        rows.append(
            {
                "event_type": event.get("event_type") or event.get("event") or "",
                "session_id": event.get("session_id", ""),
                "username": event.get("username", ""),
                "role": event.get("role", ""),
                "login_time": event.get("login_time", ""),
                "logout_time": event.get("logout_time", ""),
                "logout_type": event.get("logout_type", ""),
                "ip_address": event.get("ip_address", ""),
                "broker_selected": event.get("broker_selected", ""),
                "mode_selected": event.get("mode_selected", ""),
                "config_updated": event.get("config_updated", ""),
                "market_scan_started": event.get("market_scan_started", ""),
                "market_scan_stopped": event.get("market_scan_stopped", ""),
                "cleanup_status": event.get("background_process_cleanup_status", ""),
            }
        )
    return rows


def config_audit_rows(path: str | Path | None, limit: int = 25) -> list[dict[str, Any]]:
    """Return masked config-update audit rows for admin UI tables."""

    rows: list[dict[str, Any]] = []
    for event in read_jsonl_events(path, limit=limit):
        rows.append(
            {
                "event_time": event.get("updated_at") or event.get("event_time") or event.get("time") or "",
                "actor": event.get("actor", ""),
                "config_path": event.get("config_path", ""),
                "masked_updates": event.get("masked_updates", {}),
                "backup_path": event.get("backup_path", ""),
                "status": event.get("status", event.get("event", "")),
            }
        )
    return rows
