from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any


class ConfigVersionTracker:
    """Creates a stable config version fingerprint without exposing secrets."""

    SECRET_KEYS = ("token", "secret", "password", "api_key", "bot_token", "chat_id")

    def __init__(self, config_path: str | None = None) -> None:
        self.config_path = Path(config_path or "config/app_config.yaml")

    def version(self) -> str:
        if not self.config_path.exists():
            return "CONFIG_UNAVAILABLE"
        text = self.config_path.read_text(encoding="utf-8", errors="ignore")
        safe_lines = []
        for line in text.splitlines():
            low = line.lower()
            if any(k in low for k in self.SECRET_KEYS):
                key = line.split(":", 1)[0] if ":" in line else "secret"
                safe_lines.append(f"{key}: ***")
            else:
                safe_lines.append(line.rstrip())
        digest = hashlib.sha256("\n".join(safe_lines).encode("utf-8")).hexdigest()[:16]
        return f"CFG_{digest}"
