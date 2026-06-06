from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from hashlib import sha256
from typing import Deque, Dict

from .notification_models import NotificationEnvelope


@dataclass
class NotificationRateLimiter:
    """Prevents alert spam and duplicate Telegram/console bursts."""

    max_per_minute: int = 12
    suppress_duplicate_seconds: int = 90
    _recent_times: Deque[datetime] = field(default_factory=deque)
    _last_hash_at: Dict[str, datetime] = field(default_factory=dict)

    def allow(self, envelope: NotificationEnvelope) -> tuple[bool, str]:
        now = datetime.now()
        while self._recent_times and now - self._recent_times[0] > timedelta(minutes=1):
            self._recent_times.popleft()
        if len(self._recent_times) >= max(1, self.max_per_minute):
            return False, "rate_limit_per_minute_exceeded"

        key = self._hash(envelope)
        previous = self._last_hash_at.get(key)
        if previous and (now - previous).total_seconds() < max(0, self.suppress_duplicate_seconds):
            return False, "duplicate_suppressed"

        self._recent_times.append(now)
        self._last_hash_at[key] = now
        return True, "allowed"

    def _hash(self, envelope: NotificationEnvelope) -> str:
        # Decision IDs change every scan, so including them makes duplicate
        # suppression ineffective for repeated no-trade alerts. Suppress by
        # severity/category/message/trade_id instead.
        raw = f"{envelope.severity}|{envelope.category}|{envelope.message}|{envelope.trade_id}"
        return sha256(raw.encode("utf-8")).hexdigest()
