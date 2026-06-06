from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import time


class ScanDeadlineExceeded(RuntimeError):
    def __init__(self, stage_name: str, remaining_ms: float = 0.0) -> None:
        self.stage_name = stage_name
        self.remaining_ms = remaining_ms
        super().__init__(f"SCAN_DEADLINE_EXCEEDED at {stage_name}; remaining_ms={remaining_ms:.3f}")


@dataclass
class ScanDeadlineContext:
    cycle_id: str
    symbol: str
    deadline_monotonic: float
    soft_deadline_monotonic: float | None = None
    cancelled: bool = False
    cancel_reason: str = ""
    created_at: str = ""

    def __post_init__(self) -> None:
        if not self.created_at:
            self.created_at = datetime.now().isoformat()
        if self.soft_deadline_monotonic is None:
            self.soft_deadline_monotonic = self.deadline_monotonic

    @classmethod
    def from_timeout_seconds(cls, *, cycle_id: str, symbol: str, timeout_seconds: float, soft_ratio: float = 0.85) -> "ScanDeadlineContext":
        now = time.monotonic()
        timeout = max(0.001, float(timeout_seconds or 0.001))
        return cls(
            cycle_id=str(cycle_id or ""),
            symbol=str(symbol or "UNKNOWN"),
            deadline_monotonic=now + timeout,
            soft_deadline_monotonic=now + max(0.001, timeout * float(soft_ratio or 0.85)),
        )

    def remaining_ms(self) -> float:
        return max(0.0, (float(self.deadline_monotonic) - time.monotonic()) * 1000.0)

    def expired(self) -> bool:
        return bool(self.cancelled or time.monotonic() > float(self.deadline_monotonic))

    def check(self, stage_name: str) -> None:
        remaining = self.remaining_ms()
        if self.cancelled or remaining <= 0.0:
            raise ScanDeadlineExceeded(stage_name, remaining)

    def mark_cancelled(self, reason: str) -> None:
        self.cancelled = True
        self.cancel_reason = str(reason or "CANCELLED")
