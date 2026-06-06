from __future__ import annotations

from datetime import datetime
from typing import Any, Dict


class ManualOverrideLogger:
    """Normalises manual override actions for immutable audit rows."""

    def normalise(self, override: Any) -> Dict[str, Any]:
        if not override:
            return {"manual_override_detected": False, "human_override": ""}
        if isinstance(override, dict):
            text = override.get("action") or override.get("command") or override.get("reason") or str(override)
        else:
            text = getattr(override, "action", None) or getattr(override, "command", None) or getattr(override, "reason", None) or str(override)
        return {
            "manual_override_detected": True,
            "human_override": str(text),
            "manual_override_timestamp": datetime.now().isoformat(timespec="seconds"),
        }
