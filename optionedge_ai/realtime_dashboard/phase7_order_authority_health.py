from __future__ import annotations

from typing import Any, Mapping


def build_phase7_order_authority_health(execution_router: Any = None, last_report: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Dashboard/support data provider for Phase-7 order authority health.

    This function is intentionally read-only and side-effect free. It never calls
    broker APIs, never submits/cancels orders, and never writes dashboard files.
    """
    if last_report is None and execution_router is not None and hasattr(execution_router, "phase7_system_health_snapshot"):
        try:
            last_report = execution_router.phase7_system_health_snapshot()
        except Exception:
            last_report = {"error": "PHASE7_HEALTH_SNAPSHOT_UNAVAILABLE"}
    data = dict(last_report or {})
    return {
        "schema_version": "phase7_order_authority_dashboard_health.v1",
        "risk_gateway_decision": data.get("risk_gateway", {}),
        "broker_truth_freshness": data.get("broker_truth", {}).get("fresh", False),
        "broker_truth_version": data.get("broker_truth", {}).get("version", ""),
        "kill_switch_state": data.get("kill_switch_state", "UNKNOWN"),
        "human_approval_state": data.get("human_approval_state", "UNKNOWN"),
        "idempotency_status": data.get("idempotency_status", {}),
        "lifecycle_state": data.get("lifecycle_state", "UNKNOWN"),
        "journal_health": data.get("journal_health", {}),
        "protection_verification": data.get("protection_verification", {}),
        "fill_verification": data.get("fill_verification", {}),
        "reconciliation_status": data.get("reconciliation_status", False),
        "orphan_order_position_status": data.get("orphan_order_position_status", {}),
        "paper_live_parity_status": data.get("paper_live_parity_status", "UNKNOWN"),
        "metrics": data.get("metrics", {}),
        "trade_hot_path": False,
        "current_decision_waits_for_dashboard": False,
    }
