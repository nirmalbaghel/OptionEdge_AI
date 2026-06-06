from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import uuid4


@dataclass(frozen=True)
class AlertRecord:
    """Structured alert emitted by OptionEdge_AI.

    Every alert is notification-ready and log-ready. External channels are best
    effort only: notification failures never break trading/risk-control flow.
    """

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


class AlertManager:
    """Central alert manager for risk, execution, data and emergency events.

    Flow:
        AlertManager -> NotificationRouter -> Telegram/Console/Alert Audit Logger

    The existing LogRouter can still persist alerts under the normal `alerts`
    log category, so CSV/DB audit remains available even if notification
    channels are disabled or fail.
    """

    def __init__(self, notification_router: Optional[Any] = None) -> None:
        self.records: List[AlertRecord] = []
        self.notification_router = notification_router

    def emit(
        self,
        severity: str,
        category: str,
        message: str,
        *,
        decision_id: str = "NO_DECISION",
        trade_id: str = "NO_TRADE",
        snapshot_id: str = "NO_SNAPSHOT",
        source: str = "OPTIONEDGE_AI",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> AlertRecord:
        record = AlertRecord(
            alert_id=str(uuid4()),
            timestamp=datetime.now().isoformat(),
            severity=str(severity).upper(),
            category=str(category).upper(),
            message=str(message),
            decision_id=decision_id or "NO_DECISION",
            trade_id=trade_id or "NO_TRADE",
            snapshot_id=snapshot_id or "NO_SNAPSHOT",
            source=source,
            metadata=metadata or {},
        )
        self.records.append(record)
        if self.notification_router is not None:
            try:
                self.notification_router.publish(record)
            except Exception:
                # Alerting must never break risk/execution logic.
                pass
        return record
