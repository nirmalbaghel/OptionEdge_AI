from __future__ import annotations
import os, re
from pathlib import Path
from typing import Any, Dict
import yaml

_ENV_PATTERN = re.compile(r"\$\{([^}]+)\}")

def _expand_env(value: Any) -> Any:
    if isinstance(value, str):
        def repl(match):
            return os.getenv(match.group(1), "")
        return _ENV_PATTERN.sub(repl, value)
    if isinstance(value, dict):
        return {k: _expand_env(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_expand_env(v) for v in value]
    return value

class Settings:
    """YAML-backed configuration object with safe defaults."""
    def __init__(self, data: Dict[str, Any], path: str | None = None):
        self.data = data
        self.path = path

    @classmethod
    def load(cls, path: str | Path) -> "Settings":
        p = Path(path)
        with p.open("r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        return cls(_expand_env(data), str(p))

    def get(self, dotted: str, default: Any = None) -> Any:
        cur: Any = self.data
        for part in dotted.split('.'):
            if not isinstance(cur, dict) or part not in cur:
                return default
            cur = cur[part]
        return cur

    def require(self, dotted: str) -> Any:
        value = self.get(dotted)
        if value in (None, ""):
            raise ValueError(f"Missing required config: {dotted}")
        return value
