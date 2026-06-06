from __future__ import annotations

from dataclasses import dataclass, asdict, field
from datetime import datetime
from typing import Any, Dict, List, Optional


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


@dataclass(frozen=True)
class GovernanceIdentity:
    strategy_id: str
    algo_id: str
    config_version: str
    model_version: str
    decision_snapshot_hash: str
    input_market_data_hash: str
    risk_approval_id: str
    order_tag: str
    decision_id: str
    snapshot_id: str
    trade_id: str = "NO_TRADE"
    timestamp: str = field(default_factory=_now)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class GovernanceRecord:
    timestamp: str
    instrument: str
    mode: str
    stage: str
    status: str
    approved: bool
    strategy: str
    strategy_id: str
    algo_id: str
    order_tag: str
    config_version: str
    model_version: str
    decision_snapshot_hash: str
    input_market_data_hash: str
    risk_approval_id: str
    broker_order_id: str = ""
    reason_for_entry: str = ""
    reason_for_exit: str = ""
    human_override: str = ""
    manual_override_detected: bool = False
    compliance_status: str = "COMPLIANT"
    plain_english_summary: str = ""
    next_action: str = ""
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["warnings"] = " | ".join(self.warnings)
        return d


@dataclass(frozen=True)
class ComplianceExportRecord:
    timestamp: str
    instrument: str
    mode: str
    strategy: str
    algo_id: str
    order_tag: str
    decision_id: str
    snapshot_id: str
    trade_id: str
    broker_order_id: str
    config_version: str
    model_version: str
    decision_snapshot_hash: str
    input_market_data_hash: str
    risk_approval_id: str
    entry_reason: str
    exit_reason: str
    human_override: str
    audit_status: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
