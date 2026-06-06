from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, Optional
from uuid import uuid4


@dataclass(frozen=True)
class NotificationDeliveryResult:
    """Result of sending one alert to one notification channel."""

    channel: str
    attempted: bool
    success: bool
    status: str
    error: str = ""
    response_code: Optional[int] = None
    delivered_at: str = field(default_factory=lambda: datetime.now().isoformat())


@dataclass(frozen=True)
class NotificationEnvelope:
    """Normalized notification payload passed to all notifiers."""

    alert_id: str
    timestamp: str
    severity: str
    category: str
    message: str
    decision_id: str = "NO_DECISION"
    trade_id: str = "NO_TRADE"
    snapshot_id: str = "NO_SNAPSHOT"
    source: str = "OPTIONEDGE_AI"
    metadata: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_alert_record(cls, record: Any) -> "NotificationEnvelope":
        if isinstance(record, dict):
            data = dict(record)
        else:
            data = dict(getattr(record, "__dict__", {}))
        return cls(
            alert_id=str(data.get("alert_id") or uuid4()),
            timestamp=str(data.get("timestamp") or datetime.now().isoformat()),
            severity=str(data.get("severity") or "INFO").upper(),
            category=str(data.get("category") or "GENERAL").upper(),
            message=str(data.get("message") or ""),
            decision_id=str(data.get("decision_id") or "NO_DECISION"),
            trade_id=str(data.get("trade_id") or "NO_TRADE"),
            snapshot_id=str(data.get("snapshot_id") or "NO_SNAPSHOT"),
            source=str(data.get("source") or "OPTIONEDGE_AI"),
            metadata=data.get("metadata") if isinstance(data.get("metadata"), dict) else {},
        )
