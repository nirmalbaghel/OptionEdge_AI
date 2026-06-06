"""Masked credential audit viewer foundation for admin UX."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .audit_viewer import read_jsonl_events, sanitize_audit_value


def credential_audit_rows(path: str | Path | None, limit: int = 25) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for event in read_jsonl_events(path, limit=limit):
        masked = sanitize_audit_value("masked_value", event.get("masked_value", ""))
        rows.append(
            {
                "event_time": event.get("event_time") or event.get("updated_at") or event.get("time") or "",
                "actor": event.get("actor", ""),
                "credential_type": event.get("credential_type", ""),
                "action": event.get("action") or event.get("event", ""),
                "masked_value": masked,
                "fingerprint": event.get("fingerprint", ""),
                "status": event.get("status", ""),
                "config_reference_updated": event.get("config_reference_updated", ""),
            }
        )
    return rows
