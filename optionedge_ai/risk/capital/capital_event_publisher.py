from __future__ import annotations

from typing import Any, Dict

from .capital_decision import CapitalDecision


class CapitalEventPublisher:
    """Small adapter that converts capital decisions into dashboard/log rows."""

    def build_event(self, decision: CapitalDecision, decision_id: str = "NO_DECISION") -> Dict[str, Any]:
        payload = decision.to_dict()
        payload.update({
            "event_type": "CAPITAL_APPROVED" if decision.approved else "CAPITAL_REJECTED",
            "decision_id": decision_id,
            "trade_id": "NO_TRADE",
            "snapshot_id": f"SNAP-{decision_id}" if decision_id else "NO_SNAPSHOT",
            "status": decision.status.value if hasattr(decision.status, "value") else str(decision.status),
            "no_execution_reason": decision.reason_code or "",
            "primary_reject_reason": decision.reason_code or "",
            "human_explanation": decision.user_friendly_message or decision.reason_message,
        })
        return payload
