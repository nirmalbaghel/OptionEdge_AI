from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional


@dataclass(frozen=True)
class QuoteFreshness:
    approved: bool
    age_seconds: Optional[float]
    reason: str
    timestamp: Optional[str]


class QuoteFreshnessValidator:
    """Timestamp normalizer for Kite REST quotes, websocket ticks and cached rows."""

    def __init__(self, max_age_seconds: float = 5.0):
        self.max_age_seconds = float(max_age_seconds)

    def evaluate(self, value: Any, *, label: str = "quote") -> QuoteFreshness:
        age = self.age_seconds(value)
        timestamp = self._to_iso(value)
        if age is None:
            return QuoteFreshness(False, None, f"MISSING_QUOTE_TIMESTAMP:{label}", timestamp)
        if age > self.max_age_seconds:
            return QuoteFreshness(False, round(age, 3), f"STALE_QUOTE:{label}:{age:.2f}s>{self.max_age_seconds:.2f}s", timestamp)
        return QuoteFreshness(True, round(age, 3), f"FRESH_QUOTE:{label}:{age:.2f}s", timestamp)

    @staticmethod
    def age_seconds(value: Any) -> Optional[float]:
        dt = QuoteFreshnessValidator._parse(value)
        if dt is None:
            return None
        if dt.tzinfo is None:
            # Kite frequently returns naive local datetimes; compare as local time
            return max(0.0, (datetime.now() - dt).total_seconds())
        return max(0.0, (datetime.now(timezone.utc) - dt.astimezone(timezone.utc)).total_seconds())

    @staticmethod
    def _to_iso(value: Any) -> Optional[str]:
        dt = QuoteFreshnessValidator._parse(value)
        return dt.isoformat() if dt else (str(value) if value else None)

    @staticmethod
    def _parse(value: Any) -> Optional[datetime]:
        if not value:
            return None
        if isinstance(value, datetime):
            return value
        text = str(value).strip()
        if not text or text.lower() in {"none", "null", "nan"}:
            return None
        for candidate in (text, text.replace("Z", "+00:00")):
            try:
                return datetime.fromisoformat(candidate)
            except Exception:
                pass
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%d-%m-%Y %H:%M:%S"):
            try:
                return datetime.strptime(text[:19], fmt)
            except Exception:
                pass
        return None
