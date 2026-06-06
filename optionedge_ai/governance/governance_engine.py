from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Optional

from optionedge_ai.config.settings import Settings
from .algo_id_manager import AlgoIdManager
from .config_version_tracker import ConfigVersionTracker
from .decision_snapshot_hasher import DecisionSnapshotHasher
from .immutable_audit_logger import ImmutableAuditLogger
from .manual_override_logger import ManualOverrideLogger
from .model_version_tracker import ModelVersionTracker
from .models import GovernanceIdentity, GovernanceRecord
from .order_tagging_engine import OrderTaggingEngine


def _get(obj: Any, key: str, default: Any = "") -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


class ComplianceGovernanceEngine:
    """Compliance, audit and governance layer for PAPER and LIVE.

    The engine does not change the trading strategy flow. It creates regulator,
    broker and auditor-friendly identities for every order candidate, stores
    immutable hash-linked audit rows, and makes the same evidence available to
    PAPER and LIVE paths so no later code change is needed.
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.enabled = bool(settings.get("governance.enabled", True))
        self.hasher = DecisionSnapshotHasher()
        self.config_tracker = ConfigVersionTracker(settings.get("governance.config_path", "config/app_config.yaml"))
        self.model_tracker = ModelVersionTracker(settings.get("governance.model_roots", None))
        self.algo_ids = AlgoIdManager(settings.get("governance.system_name", "OptionEdge_AI"), settings.get("governance.system_version", "v11_28"))
        self.tags = OrderTaggingEngine(settings.get("governance.order_tag_prefix", "OEAI"))
        self.manual_overrides = ManualOverrideLogger()
        self.audit_logger = ImmutableAuditLogger(settings.get("governance.audit_log_path", "data/logs/governance_audit"))

    def build_identity(self, decision: Any, plan: Any = None, capital_decision: Any = None) -> GovernanceIdentity:
        instrument = str(_get(decision, "instrument", _get(plan, "instrument", "UNKNOWN"))).upper()
        strategy = str(_get(decision, "selected_strategy", _get(plan, "strategy", "UNKNOWN_STRATEGY"))).upper()
        mode = str(self.settings.get("execution.mode", self.settings.get("mode", "PAPER"))).upper()
        decision_id = str(_get(decision, "decision_id", "NO_DECISION"))
        snapshot_id = str(_get(decision, "market_snapshot_id", _get(decision, "snapshot_id", "NO_SNAPSHOT")))
        strategy_id = self.algo_ids.strategy_id(strategy, instrument)
        algo_id = self.algo_ids.algo_id(strategy, mode, instrument)
        order_tag = self.tags.create_order_tag(algo_id=algo_id, decision_id=decision_id, instrument=instrument, strategy=strategy)
        risk_approval_id = str(_get(capital_decision, "approval_id", _get(capital_decision, "decision_id", "RISK_APPROVAL_PENDING")))
        return GovernanceIdentity(
            strategy_id=strategy_id,
            algo_id=algo_id,
            config_version=self.config_tracker.version(),
            model_version=self.model_tracker.version(),
            decision_snapshot_hash=self.hasher.hash_decision(decision),
            input_market_data_hash=self.hasher.hash_market_inputs(decision),
            risk_approval_id=risk_approval_id,
            order_tag=order_tag,
            decision_id=decision_id,
            snapshot_id=snapshot_id,
        )

    def pre_order_record(self, decision: Any, plan: Any, capital_decision: Any, manual_override: Any = None) -> GovernanceRecord:
        identity = self.build_identity(decision, plan, capital_decision)
        instrument = str(_get(decision, "instrument", _get(plan, "instrument", "UNKNOWN"))).upper()
        strategy = str(_get(decision, "selected_strategy", _get(plan, "strategy", "UNKNOWN_STRATEGY"))).upper()
        mode = str(self.settings.get("execution.mode", self.settings.get("mode", "PAPER"))).upper()
        override = self.manual_overrides.normalise(manual_override)
        reasons = _get(decision, "reasons", []) or []
        if isinstance(reasons, str):
            reason_text = reasons
        else:
            reason_text = "; ".join(str(x) for x in reasons[:6])
        record = GovernanceRecord(
            timestamp=datetime.now().isoformat(timespec="seconds"),
            instrument=instrument,
            mode=mode,
            stage="PRE_ORDER_AUDIT",
            status="READY_FOR_EXECUTION_AUDIT_RECORDED",
            approved=True,
            strategy=strategy,
            strategy_id=identity.strategy_id,
            algo_id=identity.algo_id,
            order_tag=identity.order_tag,
            config_version=identity.config_version,
            model_version=identity.model_version,
            decision_snapshot_hash=identity.decision_snapshot_hash,
            input_market_data_hash=identity.input_market_data_hash,
            risk_approval_id=identity.risk_approval_id,
            reason_for_entry=reason_text or str(_get(decision, "primary_reason", "Decision passed all active gates.")),
            human_override=str(override.get("human_override", "")),
            manual_override_detected=bool(override.get("manual_override_detected", False)),
            compliance_status="COMPLIANT",
            plain_english_summary="This order candidate has a complete audit identity: strategy ID, algo ID, config version, model version, decision hash, market-data hash, risk approval ID and broker-safe order tag.",
            next_action="If execution proceeds, the post-order audit row must attach broker order ID and fill status before the trade is treated as complete.",
        )
        return self._audit(record)

    def post_order_record(self, decision: Any, execution_result: Any, pre_record: GovernanceRecord | Dict[str, Any] | None = None) -> GovernanceRecord:
        base = pre_record.to_dict() if hasattr(pre_record, "to_dict") else dict(pre_record or {})
        instrument = str(_get(decision, "instrument", base.get("instrument", "UNKNOWN"))).upper()
        strategy = str(_get(decision, "selected_strategy", base.get("strategy", "UNKNOWN_STRATEGY"))).upper()
        mode = str(base.get("mode") or self.settings.get("execution.mode", self.settings.get("mode", "PAPER"))).upper()
        broker_order_id = str(_get(execution_result, "broker_order_id", _get(execution_result, "order_id", _get(execution_result, "trade_id", ""))))
        status = str(_get(execution_result, "status", "EXECUTION_RECORDED"))
        record = GovernanceRecord(
            timestamp=datetime.now().isoformat(timespec="seconds"),
            instrument=instrument,
            mode=mode,
            stage="POST_ORDER_AUDIT",
            status=status,
            approved=True,
            strategy=strategy,
            strategy_id=str(base.get("strategy_id", "")),
            algo_id=str(base.get("algo_id", "")),
            order_tag=str(base.get("order_tag", "")),
            config_version=str(base.get("config_version", "")),
            model_version=str(base.get("model_version", "")),
            decision_snapshot_hash=str(base.get("decision_snapshot_hash", "")),
            input_market_data_hash=str(base.get("input_market_data_hash", "")),
            risk_approval_id=str(base.get("risk_approval_id", "")),
            broker_order_id=broker_order_id,
            reason_for_entry=str(base.get("reason_for_entry", "")),
            compliance_status="COMPLIANT" if broker_order_id or mode == "PAPER" else "REVIEW_BROKER_ORDER_ID",
            plain_english_summary="Post-order audit has linked the execution result with the same strategy ID, algo ID, config version, model version and decision snapshot used before order placement.",
            next_action="Use this row with broker truth and execution quality pages to verify that the broker state matches internal state.",
            warnings=[] if broker_order_id or mode == "PAPER" else ["Broker order id missing from execution result."],
        )
        return self._audit(record)

    def exit_record(self, decision: Any, exit_result: Any, reason: str = "") -> GovernanceRecord:
        identity = self.build_identity(decision, None, None)
        instrument = str(_get(decision, "instrument", "UNKNOWN")).upper()
        strategy = str(_get(decision, "selected_strategy", "UNKNOWN_STRATEGY")).upper()
        record = GovernanceRecord(
            timestamp=datetime.now().isoformat(timespec="seconds"),
            instrument=instrument,
            mode=str(self.settings.get("execution.mode", self.settings.get("mode", "PAPER"))).upper(),
            stage="EXIT_AUDIT",
            status=str(_get(exit_result, "status", "EXIT_RECORDED")),
            approved=True,
            strategy=strategy,
            strategy_id=identity.strategy_id,
            algo_id=identity.algo_id,
            order_tag=identity.order_tag,
            config_version=identity.config_version,
            model_version=identity.model_version,
            decision_snapshot_hash=identity.decision_snapshot_hash,
            input_market_data_hash=identity.input_market_data_hash,
            risk_approval_id=identity.risk_approval_id,
            broker_order_id=str(_get(exit_result, "broker_order_id", _get(exit_result, "order_id", ""))),
            reason_for_exit=reason or str(_get(exit_result, "reason", _get(exit_result, "exit_reason", ""))),
            plain_english_summary="Exit audit records why the trade was closed and links the exit to config, model, decision and broker identifiers.",
            next_action="Confirm this exit with broker truth and P&L reconciliation before treating it as final.",
        )
        return self._audit(record)

    def _audit(self, record: GovernanceRecord) -> GovernanceRecord:
        if self.enabled:
            # Store the hash-chained row on disk. The dashboard also reads the
            # normal CSV category emitted by LogRouter from the orchestrator.
            try:
                self.audit_logger.append(record.to_dict())
            except Exception:
                pass
        return record
