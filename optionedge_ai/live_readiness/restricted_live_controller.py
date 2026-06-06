from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List
from optionedge_ai.contracts.models import SCHEMA_VERSION

@dataclass(frozen=True)
class RestrictedLiveDecision:
    schema_version: str
    timestamp: str
    decision_id: str
    approved: bool
    status: str
    reasons: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

class RestrictedLiveController:
    """Guardrails for first-stage live trading with manual confirmation."""
    def __init__(self, settings: Any):
        self.settings = settings
    def evaluate(self, plan: Any, trades_today: int = 0) -> RestrictedLiveDecision:
        reasons: List[str] = []
        if not bool(self.settings.get('restricted_live.enabled', True)):
            reasons.append('RESTRICTED_LIVE_DISABLED')
        if trades_today >= int(self.settings.get('restricted_live.max_trades_per_day', 1)):
            reasons.append('RESTRICTED_LIVE_MAX_TRADES_REACHED')
        if bool(self.settings.get('restricted_live.require_manual_confirmation', True)):
            reasons.append('AWAITING_MANUAL_CONFIRMATION')
        return RestrictedLiveDecision(SCHEMA_VERSION, datetime.now().isoformat(), getattr(plan, 'decision_id', 'NO_DECISION'), not reasons, 'APPROVED' if not reasons else 'PENDING_OR_BLOCKED', reasons, {'trades_today': trades_today})
