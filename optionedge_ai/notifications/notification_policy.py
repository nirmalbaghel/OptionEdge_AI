from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Iterable

_SEVERITY_ORDER = {
    "DEBUG": 0,
    "INFO": 1,
    "WARN": 2,
    "WARNING": 2,
    "ERROR": 3,
    "FATAL": 4,
    "CRITICAL": 4,
    "EMERGENCY": 5,
}


def _rank(severity: str) -> int:
    return _SEVERITY_ORDER.get(str(severity).upper(), 1)


@dataclass(frozen=True)
class NotificationPolicy:
    """Config-driven filtering policy for alert notification delivery."""

    enabled: bool = True
    global_min_severity: str = "WARNING"
    muted_categories: tuple[str, ...] = ()
    enabled_categories: tuple[str, ...] = ()

    @classmethod
    def from_config(cls, cfg: Dict[str, Any] | None) -> "NotificationPolicy":
        cfg = cfg or {}
        return cls(
            enabled=bool(cfg.get("enabled", True)),
            global_min_severity=str(cfg.get("global_min_severity", "WARNING")).upper(),
            muted_categories=tuple(str(x).upper() for x in cfg.get("muted_categories", []) or []),
            enabled_categories=tuple(str(x).upper() for x in cfg.get("enabled_categories", []) or []),
        )

    def should_deliver(self, severity: str, category: str) -> bool:
        if not self.enabled:
            return False
        cat = str(category).upper()
        if cat in self.muted_categories:
            return False
        if self.enabled_categories and cat not in self.enabled_categories:
            return False
        return _rank(severity) >= _rank(self.global_min_severity)


@dataclass(frozen=True)
class ChannelPolicy:
    """Per-channel severity/category filter."""

    enabled: bool = False
    min_severity: str = "WARNING"
    categories: tuple[str, ...] = ()

    @classmethod
    def from_config(cls, cfg: Dict[str, Any] | None, default_min: str = "WARNING") -> "ChannelPolicy":
        cfg = cfg or {}
        return cls(
            enabled=bool(cfg.get("enabled", False)),
            min_severity=str(cfg.get("min_severity", default_min)).upper(),
            categories=tuple(str(x).upper() for x in cfg.get("categories", []) or []),
        )

    def allows(self, severity: str, category: str) -> bool:
        if not self.enabled:
            return False
        cat = str(category).upper()
        if self.categories and cat not in self.categories:
            return False
        return _rank(severity) >= _rank(self.min_severity)
