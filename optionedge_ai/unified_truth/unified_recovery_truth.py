from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, MutableMapping, Tuple

SCHEMA_VERSION = "11.28.62"
RECOVERY_TRUTH_LAYER = "RECOVERY_RESTART_TRUTH"

# Recovery/restart truth is intentionally broker-first.  Persisted local state can
# guide recovery, but broker positions/orders are the source of truth after a
# crash/restart.  This authority does not fabricate state; it marks unknowns as
# WAIT/RECOVERY_REQUIRED so hard enforcement can fail closed before new trades.
PENDING_ORDER_STATUSES: Tuple[str, ...] = (
    "OPEN",
    "TRIGGER PENDING",
    "VALIDATION PENDING",
    "PUT ORDER REQ RECEIVED",
    "AMO REQ RECEIVED",
    "MODIFY VALIDATION PENDING",
    "CANCEL PENDING",
)
PROTECTION_BAD_STATUSES: Tuple[str, ...] = (
    "MISSING",
    "NOT_PLACED",
    "UNVERIFIED",
    "FAILED",
    "BROKEN",
    "UNKNOWN",
)
RECOVERY_CATEGORY_HINTS: Tuple[str, ...] = (
    "restart",
    "recovery",
    "recover",
    "reconcile",
    "reconciliation",
    "startup",
    "broker_reconciliation",
    "position_reconciliation",
    "order_reconciliation",
    "protection",
    "startup_position",
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _norm(value: Any) -> str:
    if value in (None, "", "None", "null", "NULL", "NaN"):
        return ""
    return str(value).strip()


def _truth_id(category: str, record: Mapping[str, Any]) -> str:
    raw = "|".join(
        _norm(record.get(k))
        for k in (
            "truth_id",
            "decision_id",
            "trade_id",
            "snapshot_id",
            "instrument",
            "symbol",
            "broker_order_id",
            "position_id",
        )
    )
    if not raw.replace("|", ""):
        raw = f"{category}|{_now()}"
    return "UTH-" + hashlib.sha256(raw.encode("utf-8", errors="ignore")).hexdigest()[:18].upper()


def _int(value: Any, default: int = 0) -> int:
    try:
        return int(float(value or default))
    except Exception:
        return default


def _bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().upper() in {"1", "TRUE", "YES", "Y", "APPROVED", "PASS", "OK", "RECONCILED", "LIVE_FULL"}


def _text_contains(text: str, tokens: Iterable[str]) -> bool:
    t = text.lower()
    return any(tok.lower() in t for tok in tokens)


@dataclass(frozen=True)
class RecoveryRestartResult:
    schema_version: str
    timestamp: str
    truth_id: str
    correlation_id: str
    source_category: str
    instrument: str
    recovery_status: str
    recovery_action: str
    recovery_score: float
    recovery_reason: str
    startup_reconciliation_required: bool
    broker_reconciled: bool
    open_position_count: int
    pending_order_count: int
    unprotected_position_count: int
    orphan_state_count: int
    capital_resync_required: bool
    last_truth_snapshot_restored: bool
    recovery_checkpoint: str
    recovery_contract: str = (
        "startup broker reconciliation -> open trade recovery -> pending order recovery -> "
        "SL/target protection verification -> capital resync -> last truth snapshot restore"
    )
    hard_gate_contract: str = "new PAPER/LIVE trades must wait when recovery_status is RECOVERY_REQUIRED, RECOVERY_FAILED, or PROTECTION_MISSING_AFTER_RESTART"
    paper_live_scope: str = "PAPER_AND_LIVE_SAME_RECOVERY_RESTART_TRUTH"
    fake_dummy_data: bool = False
    dynamic_data_only: bool = True
    truth_layer: str = RECOVERY_TRUTH_LAYER

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class UnifiedRecoveryRestartAuthority:
    """Central recovery/restart truth for startup and post-crash safety.

    The authority accepts both direct broker reconciliation rows and generic shared
    log rows.  For normal decision/dashboard/report rows it stamps a safe
    RECOVERY_NOT_REQUIRED status; for restart/recovery/broker reconciliation rows
    it evaluates broker positions, pending orders, protection status, persisted
    open trade ids, capital resync and last truth snapshot restore evidence.
    """

    def __init__(self, settings: Any = None, state_path: str | Path | None = None) -> None:
        self.settings = settings
        default_path = Path("data/state/unified_recovery_restart_state.json")
        try:
            configured = self._get("unified_truth.recovery_restart.state_path", None)
            if configured:
                default_path = Path(str(configured))
        except Exception:
            pass
        self.state_path = Path(state_path or default_path)
        self.enabled = bool(self._get("unified_truth.recovery_restart.enabled", True))
        self.fail_closed = bool(self._get("unified_truth.recovery_restart.fail_closed", True))
        self.require_protection = bool(self._get("unified_truth.recovery_restart.require_protection_verification", True))
        self._state: Dict[str, Any] = self._load_state()

    def stamp_record(self, category: str, record: Mapping[str, Any]) -> Dict[str, Any]:
        r = dict(record)
        if not self.enabled:
            r.setdefault("recovery_status", "DISABLED")
            r.setdefault("recovery_action", "ALLOW")
            return r
        if str(category).startswith("unified_recovery_restart") or str(category).startswith("unified_published_recovery_restart"):
            return r
        result = self.evaluate_record(category, r)
        # Do not overwrite the row's primary truth_layer.  Recovery/restart is an
        # additional safety contract stamped onto all shared rows, while central
        # publish must preserve the domain layer (option-chain, decision, risk,
        # etc.) selected by the publisher.  Dedicated mirror rows carry
        # truth_layer=RECOVERY_RESTART_TRUTH.
        r["recovery_status"] = result.recovery_status
        r["recovery_action"] = result.recovery_action
        r["recovery_score"] = result.recovery_score
        r["recovery_reason"] = result.recovery_reason
        r["startup_reconciliation_required"] = result.startup_reconciliation_required
        r["broker_reconciled"] = result.broker_reconciled
        r["open_position_count"] = result.open_position_count
        r["pending_order_count"] = result.pending_order_count
        r["unprotected_position_count"] = result.unprotected_position_count
        r["orphan_state_count"] = result.orphan_state_count
        r["capital_resync_required"] = result.capital_resync_required
        r["last_truth_snapshot_restored"] = result.last_truth_snapshot_restored
        r["recovery_checkpoint"] = result.recovery_checkpoint
        r["recovery_contract"] = result.recovery_contract
        r["recovery_truth_layer"] = RECOVERY_TRUTH_LAYER
        r["recovery_contract_version"] = SCHEMA_VERSION
        return r

    def evaluate_record(self, category: str, record: Mapping[str, Any]) -> RecoveryRestartResult:
        now = str(record.get("timestamp") or record.get("logged_at") or _now())
        tid = str(record.get("truth_id") or _truth_id(category, record))
        source_text = " ".join([str(category)] + [str(k) for k in record.keys()] + [str(record.get(k, "")) for k in ("status", "action", "reason", "message", "stage")])
        is_recovery_context = _text_contains(source_text, RECOVERY_CATEGORY_HINTS)

        if not is_recovery_context:
            result = RecoveryRestartResult(
                schema_version=SCHEMA_VERSION,
                timestamp=now,
                truth_id=tid,
                correlation_id=str(record.get("correlation_id") or record.get("decision_id") or tid),
                source_category=str(category),
                instrument=str(record.get("instrument") or record.get("symbol") or "").upper(),
                recovery_status="RECOVERY_NOT_REQUIRED",
                recovery_action="ALLOW_IF_OTHER_GATES_PASS",
                recovery_score=100.0,
                recovery_reason="No restart/recovery condition is present on this shared row; normal unified truth gates still apply.",
                startup_reconciliation_required=False,
                broker_reconciled=True,
                open_position_count=0,
                pending_order_count=0,
                unprotected_position_count=0,
                orphan_state_count=0,
                capital_resync_required=False,
                last_truth_snapshot_restored=True,
                recovery_checkpoint="NORMAL_RUNTIME",
            )
            return result

        counts = self._counts(record)
        open_positions = counts["open_position_count"]
        pending_orders = counts["pending_order_count"]
        unprotected = counts["unprotected_position_count"]
        orphan_state = counts["orphan_state_count"]
        broker_reconciled = counts["broker_reconciled"]
        capital_resync_required = counts["capital_resync_required"]
        last_truth_restored = counts["last_truth_snapshot_restored"]
        explicit_recovery_required = self._explicit_recovery_required(record)
        explicit_failure = self._explicit_failure(record)

        if explicit_failure:
            status = "RECOVERY_FAILED"
            action = "NO_TRADE"
            score = 0.0
            reason = "Recovery/restart row contains failed/error status; broker/state recovery must be completed before new execution."
        elif pending_orders > 0:
            status = "PENDING_ORDER_REQUIRES_RECOVERY"
            action = "NO_TRADE" if self.fail_closed else "RECOVER_PENDING_ORDERS"
            score = 0.0 if self.fail_closed else 45.0
            reason = f"Broker has {pending_orders} pending order(s) after restart; order status must be recovered/reconciled before new trades."
        elif open_positions > 0 and self.require_protection and unprotected > 0:
            status = "PROTECTION_MISSING_AFTER_RESTART"
            action = "NO_TRADE" if self.fail_closed else "VERIFY_PROTECTION"
            score = 0.0 if self.fail_closed else 40.0
            reason = f"{unprotected} open position(s) lack verified SL/target/protection after restart."
        elif open_positions > 0 and (orphan_state > 0 or not broker_reconciled):
            status = "OPEN_POSITION_RECOVERY_REQUIRED"
            action = "NO_TRADE" if self.fail_closed else "RECOVER_OPEN_POSITIONS"
            score = 25.0
            reason = "Broker open positions do not fully match persisted state/trade lifecycle; recover open trades before new execution."
        elif capital_resync_required:
            status = "CAPITAL_RESYNC_REQUIRED"
            action = "NO_TRADE" if self.fail_closed else "RESYNC_CAPITAL"
            score = 40.0
            reason = "Capital/margin wallet requires broker-backed resync after restart."
        elif not last_truth_restored:
            status = "LAST_TRUTH_SNAPSHOT_MISSING"
            action = "NO_TRADE" if self.fail_closed else "RESTORE_LAST_TRUTH"
            score = 50.0
            reason = "Last unified truth snapshot was not restored; audit/replay continuity must be rebuilt before new execution."
        elif explicit_recovery_required:
            status = "RECOVERY_REQUIRED"
            action = "NO_TRADE" if self.fail_closed else "RECOVER"
            score = 30.0
            reason = "Recovery/restart row explicitly requires recovery before execution can continue."
        else:
            status = "RECOVERY_READY"
            action = "ALLOW_IF_OTHER_GATES_PASS"
            score = 100.0
            reason = "Startup/broker reconciliation is clean; open trades, pending orders, protection, capital and last truth snapshot are recovery-ready."

        result = RecoveryRestartResult(
            schema_version=SCHEMA_VERSION,
            timestamp=now,
            truth_id=tid,
            correlation_id=str(record.get("correlation_id") or record.get("decision_id") or tid),
            source_category=str(category),
            instrument=str(record.get("instrument") or record.get("symbol") or "").upper(),
            recovery_status=status,
            recovery_action=action,
            recovery_score=round(score, 2),
            recovery_reason=reason,
            startup_reconciliation_required=status not in {"RECOVERY_READY", "RECOVERY_NOT_REQUIRED"},
            broker_reconciled=broker_reconciled,
            open_position_count=open_positions,
            pending_order_count=pending_orders,
            unprotected_position_count=unprotected,
            orphan_state_count=orphan_state,
            capital_resync_required=capital_resync_required,
            last_truth_snapshot_restored=last_truth_restored,
            recovery_checkpoint=self._checkpoint(status),
        )
        self._remember(result)
        return result

    def build_layer(self, base: Mapping[str, Any], decision: Any = None, broker_reconciliation: Any = None, execution_record: Any = None) -> Dict[str, Any]:
        record: Dict[str, Any] = dict(base)
        if decision is not None:
            metadata = getattr(getattr(decision, "chart_snapshot", None), "metadata", {}) or {}
            if isinstance(metadata, Mapping):
                record.update({f"metadata.{k}": v for k, v in metadata.items()})
                for key in (
                    "restart_recovery_required", "broker_reconciled", "open_position_count",
                    "pending_order_count", "unprotected_position_count", "orphan_state_count",
                    "capital_resync_required", "last_truth_snapshot_restored", "recovery_status",
                ):
                    if key in metadata:
                        record[key] = metadata[key]
        if isinstance(broker_reconciliation, Mapping):
            record.update(broker_reconciliation)
        elif broker_reconciliation is not None:
            try:
                record.update({k: getattr(broker_reconciliation, k) for k in dir(broker_reconciliation) if not k.startswith("_") and isinstance(getattr(broker_reconciliation, k), (str, int, float, bool, list, tuple, dict, type(None)))})
            except Exception:
                record["broker_reconciliation"] = str(broker_reconciliation)
        if isinstance(execution_record, Mapping):
            record.update({f"execution.{k}": v for k, v in execution_record.items()})
            record.update(execution_record)
        record.setdefault("source_category", "unified_recovery_readiness")
        result = self.evaluate_record("unified_recovery_readiness", record)
        status = result.recovery_status
        action = "ALLOW" if status in {"RECOVERY_READY", "RECOVERY_NOT_REQUIRED"} else "NO_TRADE"
        return {
            **dict(base),
            "layer": RECOVERY_TRUTH_LAYER,
            "truth_layer": RECOVERY_TRUTH_LAYER,
            "status": status,
            "score": result.recovery_score,
            "approved": action != "NO_TRADE",
            "action": action,
            "reason": result.recovery_reason,
            "recovery_status": result.recovery_status,
            "recovery_action": result.recovery_action,
            "recovery_score": result.recovery_score,
            "startup_reconciliation_required": result.startup_reconciliation_required,
            "broker_reconciled": result.broker_reconciled,
            "open_position_count": result.open_position_count,
            "pending_order_count": result.pending_order_count,
            "unprotected_position_count": result.unprotected_position_count,
            "orphan_state_count": result.orphan_state_count,
            "capital_resync_required": result.capital_resync_required,
            "last_truth_snapshot_restored": result.last_truth_snapshot_restored,
            "recovery_checkpoint": result.recovery_checkpoint,
            "contract": result.recovery_contract,
            "diagnostics.recovery_status": result.recovery_status,
            "diagnostics.recovery_checkpoint": result.recovery_checkpoint,
            "diagnostics.open_position_count": result.open_position_count,
            "diagnostics.pending_order_count": result.pending_order_count,
            "diagnostics.unprotected_position_count": result.unprotected_position_count,
            "diagnostics.capital_resync_required": result.capital_resync_required,
            "diagnostics.last_truth_snapshot_restored": result.last_truth_snapshot_restored,
        }

    def mirror_categories(self, category: str, record: Mapping[str, Any]) -> List[Tuple[str, Dict[str, Any]]]:
        if str(category).startswith("unified_recovery_restart") or str(category).startswith("unified_published_recovery_restart"):
            return []
        result = self.evaluate_record(category, record)
        row = {**dict(record), **result.to_dict(), "truth_layer": RECOVERY_TRUTH_LAYER, "source_category": category}
        rows = [("unified_recovery_restart_truth", row), ("unified_recovery_restart_status", row)]
        if result.startup_reconciliation_required or result.recovery_status not in {"RECOVERY_READY", "RECOVERY_NOT_REQUIRED"}:
            rows.append(("unified_recovery_restart_violations", row))
        return rows

    def _counts(self, record: Mapping[str, Any]) -> Dict[str, Any]:
        positions = self._list_value(record, "open_positions", "broker_summary.open_positions", "positions", "broker_positions")
        pending = self._list_value(record, "pending_orders", "broker_summary.pending_orders", "orders", "broker_orders")
        open_count = self._first_int(record, "open_position_count", "open_positions_count", "broker_open_position_count")
        pending_count = self._first_int(record, "pending_order_count", "pending_orders_count", "broker_pending_order_count")
        if open_count == 0 and positions:
            open_count = sum(1 for p in positions if self._position_qty(p) != 0)
        if pending_count == 0 and pending:
            pending_count = sum(1 for o in pending if str(self._get_item(o, "status")).upper() in PENDING_ORDER_STATUSES)
        protection = str(self._first(record, "protection_status", "sl_verified", "target_verified", "broker_protection_status", default="")).upper()
        unprotected = self._first_int(record, "unprotected_position_count", "protection_missing_count", "missing_protection_count")
        if unprotected == 0 and open_count > 0 and protection in PROTECTION_BAD_STATUSES:
            unprotected = open_count
        state_open = self._list_value(record, "open_trade_ids", "state_summary.open_trade_ids", "persisted_open_trade_ids")
        orphan_state = self._first_int(record, "orphan_state_count", "broker_state_mismatch_count")
        if orphan_state == 0 and open_count > 0 and not state_open and str(record.get("state_summary.open_trade_ids", "")).strip() in {"", "[]"}:
            orphan_state = open_count
        return {
            "open_position_count": open_count,
            "pending_order_count": pending_count,
            "unprotected_position_count": unprotected,
            "orphan_state_count": orphan_state,
            "broker_reconciled": _bool(self._first(record, "broker_reconciled", "reconciled", "approved", default=True)) and orphan_state == 0,
            "capital_resync_required": _bool(self._first(record, "capital_resync_required", "margin_resync_required", "wallet_resync_required", default=False)),
            "last_truth_snapshot_restored": _bool(self._first(record, "last_truth_snapshot_restored", "truth_snapshot_restored", "replay_restored", default=True)),
        }

    def _explicit_recovery_required(self, record: Mapping[str, Any]) -> bool:
        text = " ".join(str(record.get(k, "")) for k in ("status", "action", "reason", "message", "recovery_status", "recovery_action")).upper()
        return _bool(record.get("recovery_required")) or any(tok in text for tok in ("RECOVERY_REQUIRED", "RECOVER_BEFORE", "STARTUP_RECONCILIATION_REQUIRED"))

    def _explicit_failure(self, record: Mapping[str, Any]) -> bool:
        text = " ".join(str(record.get(k, "")) for k in ("status", "action", "reason", "message", "error", "exception", "recovery_status")).upper()
        return any(tok in text for tok in ("FAILED", "ERROR", "EXCEPTION", "BROKER_DESYNC_FATAL"))

    def _checkpoint(self, status: str) -> str:
        mapping = {
            "RECOVERY_READY": "RECOVERY_COMPLETE",
            "RECOVERY_NOT_REQUIRED": "NORMAL_RUNTIME",
            "PENDING_ORDER_REQUIRES_RECOVERY": "PENDING_ORDER_RECOVERY",
            "PROTECTION_MISSING_AFTER_RESTART": "PROTECTION_VERIFICATION",
            "OPEN_POSITION_RECOVERY_REQUIRED": "OPEN_TRADE_RECOVERY",
            "CAPITAL_RESYNC_REQUIRED": "CAPITAL_RESYNC",
            "LAST_TRUTH_SNAPSHOT_MISSING": "TRUTH_SNAPSHOT_RESTORE",
            "RECOVERY_FAILED": "MANUAL_INTERVENTION_REQUIRED",
        }
        return mapping.get(status, "STARTUP_RECONCILIATION")

    def _remember(self, result: RecoveryRestartResult) -> None:
        self._state["last_result"] = result.to_dict()
        self._state["updated_at"] = result.timestamp
        self._save_state()

    def _list_value(self, record: Mapping[str, Any], *keys: str) -> List[Any]:
        for key in keys:
            value = record.get(key)
            if value in (None, "") and "." in key:
                value = self._nested(record, key)
            if isinstance(value, list):
                return value
            if isinstance(value, tuple):
                return list(value)
            if isinstance(value, str) and value.strip().startswith("["):
                try:
                    parsed = json.loads(value)
                    if isinstance(parsed, list):
                        return parsed
                except Exception:
                    pass
        return []

    def _first(self, record: Mapping[str, Any], *keys: str, default: Any = "") -> Any:
        for key in keys:
            value = record.get(key)
            if value in (None, "") and "." in key:
                value = self._nested(record, key)
            if value not in (None, "", "None", "null", "[]"):
                return value
        return default

    def _first_int(self, record: Mapping[str, Any], *keys: str) -> int:
        for key in keys:
            value = self._first(record, key, default="")
            if value not in (None, ""):
                return _int(value, 0)
        return 0

    def _nested(self, record: Mapping[str, Any], dotted: str) -> Any:
        cur: Any = record
        for part in dotted.split("."):
            if isinstance(cur, Mapping):
                cur = cur.get(part)
            else:
                return None
        return cur

    def _get_item(self, item: Any, key: str) -> Any:
        if isinstance(item, Mapping):
            return item.get(key)
        return getattr(item, key, None)

    def _position_qty(self, item: Any) -> int:
        return _int(self._get_item(item, "quantity") or self._get_item(item, "net_quantity") or self._get_item(item, "qty"), 0)

    def _get(self, key: str, default: Any = None) -> Any:
        try:
            return self.settings.get(key, default)
        except Exception:
            return default

    def _load_state(self) -> Dict[str, Any]:
        try:
            if self.state_path.exists():
                data = json.loads(self.state_path.read_text(encoding="utf-8"))
                return data if isinstance(data, dict) else {}
        except Exception:
            return {}
        return {}

    def _save_state(self) -> None:
        try:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.state_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._state, indent=2, sort_keys=True), encoding="utf-8")
            os.replace(tmp, self.state_path)
        except Exception:
            pass
