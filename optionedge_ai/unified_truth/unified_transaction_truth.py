from __future__ import annotations

import hashlib
import json
import os
import atexit
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, MutableMapping, Tuple

SCHEMA_VERSION = "11.28.61"
TRANSACTION_TRUTH_LAYER = "TRANSACTION_ATOMICITY_TRUTH"

# Institution-grade trade transaction sequence.  The same transaction_id should
# move forward through these phases.  Post-order phases are not required before
# order routing; missing/failed already-due phases trigger recovery instead of
# allowing an inconsistent silent state.
TRANSACTION_SEQUENCE: Tuple[str, ...] = (
    "DECISION_SNAPSHOT_FROZEN",
    "RISK_APPROVED",
    "EXECUTION_INTENT_CREATED",
    "PRE_ORDER_AUDIT_WRITTEN",
    "ORDER_SENT",
    "BROKER_RESPONSE_CAPTURED",
    "POST_ORDER_AUDIT_WRITTEN",
    "DASHBOARD_REPORT_UPDATED",
)
PRE_ORDER_REQUIRED_PHASES: Tuple[str, ...] = (
    "DECISION_SNAPSHOT_FROZEN",
    "RISK_APPROVED",
    "EXECUTION_INTENT_CREATED",
    "PRE_ORDER_AUDIT_WRITTEN",
)
FAILURE_WORDS = (
    "ERROR",
    "FAILED",
    "FAILURE",
    "EXCEPTION",
    "REJECTED",
    "CANCELLED",
    "BROKER_DESYNC",
    "PROTECTION_MISSING",
    "MISMATCH",
    "PARTIAL_TRANSACTION",
    "RECOVERY_REQUIRED",
)


@dataclass(frozen=True)
class TransactionAtomicityResult:
    schema_version: str
    timestamp: str
    truth_id: str
    transaction_id: str
    transaction_phase: str
    transaction_status: str
    transaction_action: str
    transaction_score: float
    transaction_reason: str
    transaction_completed_sequence: str
    transaction_missing_sequence: str
    transaction_next_expected_phase: str
    transaction_recovery_required: bool
    transaction_partial_failure: bool
    transaction_contract: str = (
        "decision snapshot frozen -> risk approved -> execution intent created -> "
        "pre-order audit written -> order sent -> broker response captured -> "
        "post-order audit written -> dashboard/report updated"
    )
    paper_live_scope: str = "PAPER_AND_LIVE_SAME_ATOMICITY_CONTRACT"
    fake_dummy_data: bool = False
    dynamic_data_only: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class UnifiedTransactionAtomicityAuthority:
    """Central transaction/atomicity truth for trading side effects.

    Specialist modules may still calculate decisions, risk, order plans, broker
    responses and reports, but every shared row written through LogRouter gets
    a transaction_id and transaction-phase contract.  The authority is
    intentionally fail-safe: failed/interrupted phases are marked
    RECOVERY_REQUIRED/PARTIAL_TRANSACTION so hard enforcement and dashboard can
    stop treating the transaction as clean.
    """

    def __init__(self, settings: Any = None, state_path: str | None = None) -> None:
        self.settings = settings
        default_path = Path("data/state/unified_transaction_ledger.json")
        try:
            configured = self._get("unified_truth.transaction_atomicity.ledger_path", None)
            default_path = Path(configured or default_path)
        except Exception:
            pass
        self.state_path = Path(state_path or default_path)
        self.enabled = bool(self._get("unified_truth.transaction_atomicity.enabled", True))
        self.fail_closed = bool(self._get("unified_truth.transaction_atomicity.fail_closed", True))
        self.persist_mode = str(self._get("unified_truth.transaction_atomicity.persist_mode", "buffered")).lower()
        self.flush_every_records = max(1, int(self._get("unified_truth.transaction_atomicity.flush_every_records", 100) or 100))
        self._dirty_records = 0
        self._ledger = self._load_ledger()
        atexit.register(self.flush)

    def stamp_record(self, category: str, record: Mapping[str, Any]) -> Dict[str, Any]:
        r = dict(record)
        if not self.enabled:
            r.setdefault("transaction_status", "DISABLED")
            r.setdefault("transaction_action", "ALLOW")
            return r
        if str(category).startswith("unified_transaction_atomicity") or str(category).startswith("unified_published_transaction_atomicity"):
            return r
        result = self.evaluate_record(category, r)
        r.update(result.to_dict())
        r.setdefault("truth_layer", r.get("truth_layer") or TRANSACTION_TRUTH_LAYER)
        return r

    def evaluate_record(self, category: str, record: Mapping[str, Any]) -> TransactionAtomicityResult:
        now = str(record.get("timestamp") or record.get("logged_at") or datetime.now().isoformat(timespec="seconds"))
        truth_id = str(record.get("truth_id") or self._truth_id(category, record))
        transaction_id = str(record.get("transaction_id") or self._transaction_id(record, truth_id))
        phase = self._detect_phase(category, record)
        failed = self._is_failure(record)
        phase_index = TRANSACTION_SEQUENCE.index(phase) if phase in TRANSACTION_SEQUENCE else -1
        entry = self._ledger.setdefault(transaction_id, {"phases": {}, "created_at": now, "truth_id": truth_id})
        entry["truth_id"] = truth_id
        entry["updated_at"] = now
        if phase != "OBSERVE_ONLY":
            entry.setdefault("phases", {})[phase] = {"timestamp": now, "category": category, "failed": failed}
        phases = entry.get("phases", {}) if isinstance(entry, dict) else {}
        completed = [p for p in TRANSACTION_SEQUENCE if p in phases]
        next_expected = next((p for p in TRANSACTION_SEQUENCE if p not in phases), "TRANSACTION_SEQUENCE_COMPLETE")
        missing_due: List[str] = []
        if phase_index >= 0:
            for expected in TRANSACTION_SEQUENCE[:phase_index]:
                if expected not in phases:
                    missing_due.append(expected)
        partial_failure = bool(failed or any(bool(v.get("failed")) for v in phases.values() if isinstance(v, dict)))
        recovery_required = partial_failure or bool(missing_due)
        if recovery_required:
            status = "RECOVERY_REQUIRED" if partial_failure else "PARTIAL_TRANSACTION"
            action = "NO_TRADE" if self.fail_closed else "RECOVER_BEFORE_NEXT_STEP"
            score = 0.0 if partial_failure else 45.0
            reason = self._reason(category, record, status, missing_due, phase)
        elif phase == "OBSERVE_ONLY":
            status = "OBSERVED"
            action = "PRESERVE"
            score = 75.0
            reason = "Record is not a trading side-effect phase; transaction correlation is preserved for audit."
        elif all(p in phases for p in PRE_ORDER_REQUIRED_PHASES) and phase in PRE_ORDER_REQUIRED_PHASES:
            status = "PRE_ORDER_ATOMICITY_READY"
            action = "ALLOW"
            score = 100.0
            reason = "Pre-order atomic sequence is complete and auditable before execution routing."
        elif phase in PRE_ORDER_REQUIRED_PHASES:
            status = "TRANSACTION_IN_PROGRESS"
            action = "CONTINUE_SEQUENCE"
            score = 90.0
            reason = "Transaction is progressing through required pre-order atomic sequence."
        elif phase in TRANSACTION_SEQUENCE:
            status = "TRANSACTION_IN_PROGRESS"
            action = "PRESERVE_AND_CONTINUE"
            score = 90.0
            reason = "Post-order/reporting transaction phase recorded successfully."
        else:
            status = "OBSERVED"
            action = "PRESERVE"
            score = 75.0
            reason = "Record is audit-visible and linked to transaction truth."
        self._mark_dirty(force=recovery_required or phase in {"ORDER_SENT", "BROKER_RESPONSE_CAPTURED", "POST_ORDER_AUDIT_WRITTEN"})
        return TransactionAtomicityResult(
            schema_version=SCHEMA_VERSION,
            timestamp=now,
            truth_id=truth_id,
            transaction_id=transaction_id,
            transaction_phase=phase,
            transaction_status=status,
            transaction_action=action,
            transaction_score=round(score, 2),
            transaction_reason=reason,
            transaction_completed_sequence=" -> ".join(completed),
            transaction_missing_sequence=" -> ".join(missing_due),
            transaction_next_expected_phase=next_expected,
            transaction_recovery_required=recovery_required,
            transaction_partial_failure=partial_failure,
        )

    def build_layer(self, base: Mapping[str, Any], execution_record: Any = None) -> Dict[str, Any]:
        record = dict(base)
        if isinstance(execution_record, Mapping):
            record.update({f"execution.{k}": v for k, v in execution_record.items()})
            record.update(execution_record)
        category = str(record.get("source_category") or record.get("log_category") or "unified_decision_truth")
        result = self.evaluate_record(category, record)
        status = result.transaction_status
        if status in {"RECOVERY_REQUIRED", "PARTIAL_TRANSACTION"}:
            layer_status = status
            action = "NO_TRADE" if self.fail_closed else "RECOVER_BEFORE_NEXT_STEP"
            score = result.transaction_score
        elif status in {"PRE_ORDER_ATOMICITY_READY", "TRANSACTION_IN_PROGRESS", "OBSERVED"}:
            layer_status = "LIVE_FULL" if status == "PRE_ORDER_ATOMICITY_READY" else status
            action = "ALLOW" if status != "OBSERVED" else "PRESERVE"
            score = max(75.0, result.transaction_score)
        else:
            layer_status = status
            action = result.transaction_action
            score = result.transaction_score
        return {
            **dict(base),
            "layer": TRANSACTION_TRUTH_LAYER,
            "truth_layer": TRANSACTION_TRUTH_LAYER,
            "status": layer_status,
            "score": score,
            "approved": action not in {"NO_TRADE", "BLOCK"},
            "action": action,
            "reason": result.transaction_reason,
            "transaction_id": result.transaction_id,
            "transaction_phase": result.transaction_phase,
            "transaction_status": result.transaction_status,
            "transaction_action": result.transaction_action,
            "transaction_score": result.transaction_score,
            "transaction_completed_sequence": result.transaction_completed_sequence,
            "transaction_missing_sequence": result.transaction_missing_sequence,
            "transaction_next_expected_phase": result.transaction_next_expected_phase,
            "transaction_recovery_required": result.transaction_recovery_required,
            "transaction_partial_failure": result.transaction_partial_failure,
            "contract": result.transaction_contract,
            "diagnostics.transaction_phase": result.transaction_phase,
            "diagnostics.transaction_status": result.transaction_status,
            "diagnostics.transaction_next_expected_phase": result.transaction_next_expected_phase,
        }

    def mirror_categories(self, category: str, record: Mapping[str, Any]) -> List[Tuple[str, Dict[str, Any]]]:
        if str(category).startswith("unified_transaction_atomicity") or str(category).startswith("unified_published_transaction_atomicity"):
            return []
        result = self.evaluate_record(category, record)
        row = {**dict(record), **result.to_dict(), "truth_layer": TRANSACTION_TRUTH_LAYER, "source_category": category}
        rows = [("unified_transaction_atomicity_truth", row), ("unified_transaction_atomicity_status", row)]
        if result.transaction_recovery_required or result.transaction_partial_failure:
            rows.append(("unified_transaction_atomicity_violations", row))
        return rows

    def _detect_phase(self, category: str, record: Mapping[str, Any]) -> str:
        cat = str(category).lower()
        # Do not classify purely from field names such as broker_order_id; many
        # pre-order records carry empty identity columns.  Use category plus
        # actual non-empty status/stage/event values, and only include key names
        # when their values are present.
        value_parts = [str(record.get(k, "")).lower() for k in ("status", "action", "stage", "event", "event_type", "message", "reason")]
        valued_keys = [str(k).lower() for k, v in record.items() if v not in (None, "", "NO_ORDER", "NO_TRADE", "NO_DECISION")]
        combined = " ".join([cat] + value_parts + valued_keys)
        if any(token in combined for token in ("post_order_audit", "post-order", "order_lifecycle", "fill_verified", "protection_status")):
            return "POST_ORDER_AUDIT_WRITTEN"
        if any(token in combined for token in ("broker_response", "broker_order", "order_response", "fill", "executed", "filled")):
            return "BROKER_RESPONSE_CAPTURED"
        if any(token in combined for token in ("order_sent", "order_placed", "send_order", "paper_order", "live_order", "smart_execution", "executions")):
            return "ORDER_SENT"
        if any(token in combined for token in ("pre_order_audit", "governance_audit", "compliance", "order_tag")):
            return "PRE_ORDER_AUDIT_WRITTEN"
        if any(token in combined for token in ("execution_intent", "execution_plan", "order_plan", "executable_plan", "trade_plan")):
            return "EXECUTION_INTENT_CREATED"
        if any(token in combined for token in ("risk_approved", "capital_approved", "risk_capital", "capital_events", "risk")):
            return "RISK_APPROVED"
        if any(token in combined for token in ("decision", "signal", "trade_candidates", "snapshot_frozen", "decision_snapshot")):
            return "DECISION_SNAPSHOT_FROZEN"
        if any(token in combined for token in ("dashboard", "report", "excel", "alert", "telegram", "audit")):
            return "DASHBOARD_REPORT_UPDATED"
        return "OBSERVE_ONLY"

    def _is_failure(self, record: Mapping[str, Any]) -> bool:
        text = " ".join(str(record.get(k, "")) for k in ("status", "action", "reason", "message", "error", "exception", "no_execution_reason")).upper()
        return any(word in text for word in FAILURE_WORDS)

    def _reason(self, category: str, record: Mapping[str, Any], status: str, missing: Iterable[str], phase: str) -> str:
        explicit = record.get("reason") or record.get("error") or record.get("exception") or record.get("no_execution_reason")
        if explicit:
            return f"{status}: {explicit}"
        if missing:
            return f"{status}: transaction reached {phase} before required prior phases were logged: {' -> '.join(missing)}. Recovery/reconciliation required before execution continues."
        return f"{status}: category={category} phase={phase}. Recovery/reconciliation required before execution continues."

    def _transaction_id(self, record: Mapping[str, Any], truth_id: str) -> str:
        for key in ("transaction_id", "execution_id", "order_id", "broker_order_id", "trade_id", "decision_id", "idempotency_key", "correlation_id"):
            value = record.get(key)
            if value not in (None, "", "NO_TRADE", "NO_DECISION"):
                digest = hashlib.sha256(str(value).encode("utf-8", errors="ignore")).hexdigest()[:18].upper()
                return "UTX-" + digest
        digest = hashlib.sha256(str(truth_id).encode("utf-8", errors="ignore")).hexdigest()[:18].upper()
        return "UTX-" + digest

    def _truth_id(self, category: str, record: Mapping[str, Any]) -> str:
        basis = "|".join(str(record.get(k) or "") for k in ("decision_id", "trade_id", "snapshot_id", "instrument"))
        if not basis.replace("|", ""):
            basis = "|".join([category, str(record.get("timestamp") or record.get("logged_at") or datetime.now().date())])
        return "UTH-" + hashlib.sha256(basis.encode("utf-8", errors="ignore")).hexdigest()[:18].upper()

    def _mark_dirty(self, force: bool = False) -> None:
        self._dirty_records += 1
        if self.persist_mode == "immediate" or force or self._dirty_records >= self.flush_every_records:
            self._save_ledger_safely()
            self._dirty_records = 0

    def flush(self) -> None:
        if self._dirty_records:
            self._save_ledger_safely()
            self._dirty_records = 0

    def _load_ledger(self) -> Dict[str, Any]:
        try:
            if self.state_path.exists():
                data = json.loads(self.state_path.read_text(encoding="utf-8"))
                return data if isinstance(data, dict) else {}
        except Exception:
            return {}
        return {}

    def _save_ledger_safely(self) -> None:
        try:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.state_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._ledger, indent=2, sort_keys=True), encoding="utf-8")
            os.replace(tmp, self.state_path)
        except Exception:
            # Transaction truth must fail safe through status fields; disk writes
            # must not crash the trading loop.
            pass

    def _get(self, key: str, default: Any = None) -> Any:
        try:
            return self.settings.get(key, default)
        except Exception:
            return default
