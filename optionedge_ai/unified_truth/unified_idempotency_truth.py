from __future__ import annotations

import hashlib
import json
import atexit
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, MutableMapping, Optional, Tuple

IDEMPOTENCY_DEDUP_VERSION = "11.28.60"
IDEMPOTENCY_TRUTH_LAYER = "IDEMPOTENCY_DEDUP_TRUTH"

# Categories where duplicate publication may be normal for telemetry but dangerous
# when the same intent reaches execution/alerts/reports.  The authority therefore
# stamps all reusable rows and classifies critical duplicate intents as BLOCK.
CRITICAL_CATEGORY_TOKENS: Tuple[str, ...] = (
    "order",
    "execution",
    "executions",
    "trade",
    "trades",
    "paper_executor",
    "live_executor",
    "smart_execution",
    "telegram",
    "alert",
    "notification",
    "report",
    "excel",
    "signal",
    "decision",
)

BLOCK_CATEGORY_TOKENS: Tuple[str, ...] = (
    "order",
    "execution",
    "executions",
    "live_executor",
    "paper_executor",
    "smart_execution",
    "broker_order",
)

OBSERVE_ONLY_TOKENS: Tuple[str, ...] = (
    "dashboard",
    "audit",
    "unified_",
    "read_only",
)

KEY_FIELDS: Tuple[str, ...] = (
    "instrument",
    "symbol",
    "underlying",
    "mode",
    "strategy",
    "selected_strategy",
    "decision_id",
    "signal_id",
    "trade_id",
    "order_id",
    "broker_order_id",
    "position_id",
    "execution_id",
    "risk_approval_id",
    "alert_id",
    "report_id",
    "snapshot_id",
    "option_chain_snapshot_id",
    "expiry",
    "strike",
    "option_type",
    "side",
    "transaction_type",
    "quantity",
    "qty",
    "leg_summary",
    "order_type",
    "product",
    "exchange",
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _norm(value: Any) -> str:
    if value in (None, "", "None", "null", "NULL", "NaN"):
        return ""
    if isinstance(value, float):
        return f"{value:.8g}"
    return str(value).strip()


def _category_has(category: str, tokens: Iterable[str]) -> bool:
    c = str(category or "").lower()
    return any(token in c for token in tokens)


@dataclass(frozen=True)
class IdempotencyDedupResult:
    timestamp: str
    truth_id: str
    correlation_id: str
    source_category: str
    instrument: str
    idempotency_key: str
    idempotency_scope: str
    dedupe_status: str
    dedupe_action: str
    dedupe_score: float
    dedupe_reason: str
    first_seen_at: str
    last_seen_at: str
    seen_count: int
    duplicate_count: int
    dedupe_window_seconds: int
    duplicate_guard_contract: str = "same signal/order/alert/report intent must preserve one idempotency_key; duplicate critical order/execution intents must block before broker routing."
    order_submission_lock_contract: str = "order submission requires a stable idempotency key and an execution lock; retries must reuse the same key instead of creating new orders."
    same_symbol_open_trade_guard: str = "same-symbol/same-strategy duplicate trades remain blocked unless an explicit central truth override exists."
    fake_dummy_data: bool = False
    dynamic_data_only: bool = True
    idempotency_contract_version: str = IDEMPOTENCY_DEDUP_VERSION
    truth_layer: str = IDEMPOTENCY_TRUTH_LAYER

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class UnifiedIdempotencyDedupAuthority:
    """Central idempotency/deduplication authority for shared trading truth.

    Specialist modules may still create domain events, but any reusable signal,
    order, execution, alert, report or dashboard row written through LogRouter is
    stamped with a deterministic idempotency key.  The authority persists a small
    ledger so duplicate order/execution intents can be detected across restarts.
    """

    def __init__(self, state_path: str | Path | None = None, dedupe_window_seconds: int = 900, settings: Any = None) -> None:
        self.settings = settings
        self.state_path = Path(state_path or self._get("unified_truth.idempotency.ledger_path", "data/state/unified_idempotency_ledger.json"))
        self.dedupe_window_seconds = int(self._get("unified_truth.idempotency.dedupe_window_seconds", dedupe_window_seconds) or 900)
        self.persist_mode = str(self._get("unified_truth.idempotency.persist_mode", "buffered")).lower()
        self.flush_every_records = max(1, int(self._get("unified_truth.idempotency.flush_every_records", 100) or 100))
        self._ledger: Dict[str, Dict[str, Any]] = {}
        self._loaded = False
        self._dirty_records = 0
        atexit.register(self.flush)

    def stamp_record(self, category: str, record: Mapping[str, Any]) -> Dict[str, Any]:
        r = dict(record)
        result = self.evaluate(category, r)
        r.setdefault("truth_layer", r.get("truth_layer") or IDEMPOTENCY_TRUTH_LAYER)
        r["idempotency_key"] = result.idempotency_key
        r["idempotency_scope"] = result.idempotency_scope
        r["dedupe_status"] = result.dedupe_status
        r["dedupe_action"] = result.dedupe_action
        r["dedupe_score"] = result.dedupe_score
        r["dedupe_reason"] = result.dedupe_reason
        r["dedupe_seen_count"] = result.seen_count
        r["duplicate_count"] = result.duplicate_count
        r["dedupe_window_seconds"] = result.dedupe_window_seconds
        r["idempotency_contract_version"] = IDEMPOTENCY_DEDUP_VERSION
        r["duplicate_guard_contract"] = result.duplicate_guard_contract
        r["order_submission_lock_contract"] = result.order_submission_lock_contract
        r["same_symbol_open_trade_guard"] = result.same_symbol_open_trade_guard
        return r

    def evaluate(self, category: str, record: Mapping[str, Any]) -> IdempotencyDedupResult:
        self._load()
        key, scope = self.build_key(category, record)
        now = _now()
        entry = self._ledger.get(key)
        first_seen = str(entry.get("first_seen_at")) if entry else now
        count = int(entry.get("seen_count", 0)) + 1 if entry else 1
        duplicate_count = max(0, count - 1)
        critical = _category_has(category, CRITICAL_CATEGORY_TOKENS)
        blockable = _category_has(category, BLOCK_CATEGORY_TOKENS)
        observe_only = _category_has(category, OBSERVE_ONLY_TOKENS)

        if not key:
            status = "IDEMPOTENCY_KEY_MISSING"
            action = "BLOCK_CRITICAL_OR_WARN_VISIBLE_ONLY" if critical else "WARN"
            score = 0.0
            reason = "No stable idempotency key could be built; shared data cannot be trusted for duplicate-safe execution."
        elif duplicate_count == 0:
            status = "IDEMPOTENCY_UNIQUE"
            action = "ALLOW_IF_OTHER_GATES_PASS"
            score = 1.0
            reason = "First observation for this idempotency key within the persistent central ledger."
        elif blockable and not observe_only:
            status = "DUPLICATE_INTENT_BLOCK_REQUIRED"
            action = "BLOCK_EXECUTION_DUPLICATE"
            score = 0.0
            reason = "Duplicate order/execution intent detected for the same idempotency key; broker routing must fail closed."
        else:
            status = "DUPLICATE_VISIBLE_ONLY"
            action = "DEDUPLICATE_FOR_DASHBOARD_REPORT_ALERT"
            score = 0.35
            reason = "Duplicate reusable row detected; keep visible for audit/report but do not treat as a new decision-grade intent."

        self._ledger[key] = {
            "first_seen_at": first_seen,
            "last_seen_at": now,
            "seen_count": count,
            "source_category": category,
            "truth_id": _norm(record.get("truth_id")),
            "instrument": _norm(record.get("instrument") or record.get("symbol") or record.get("underlying")),
            "scope": scope,
            "status": status,
            "action": action,
        }
        self._mark_dirty(force=blockable and not observe_only)

        return IdempotencyDedupResult(
            timestamp=now,
            truth_id=_norm(record.get("truth_id")) or key[:24],
            correlation_id=_norm(record.get("correlation_id")) or _norm(record.get("decision_id")) or key[:24],
            source_category=str(category),
            instrument=_norm(record.get("instrument") or record.get("symbol") or record.get("underlying")).upper(),
            idempotency_key=key,
            idempotency_scope=scope,
            dedupe_status=status,
            dedupe_action=action,
            dedupe_score=score,
            dedupe_reason=reason,
            first_seen_at=first_seen,
            last_seen_at=now,
            seen_count=count,
            duplicate_count=duplicate_count,
            dedupe_window_seconds=self.dedupe_window_seconds,
        )

    def build_key(self, category: str, record: Mapping[str, Any]) -> Tuple[str, str]:
        scope = self._scope(category, record)
        components: Dict[str, str] = {"category_scope": scope}
        for field in KEY_FIELDS:
            value = _norm(record.get(field))
            if value:
                canonical = "instrument" if field in {"symbol", "underlying"} else "quantity" if field == "qty" else field
                components.setdefault(canonical, value.upper() if canonical == "instrument" else value)
        # Use truth/decision identifiers when available; otherwise fall back to a
        # normalized payload subset.  This avoids random timestamps causing every
        # retry to look unique while still separating different strategy intents.
        if not any(components.get(k) for k in ("decision_id", "signal_id", "trade_id", "order_id", "broker_order_id", "alert_id", "report_id")):
            payload_fields = {k: _norm(v) for k, v in record.items() if k in KEY_FIELDS or k.endswith("_id")}
            components.update({k: v for k, v in payload_fields.items() if v})
        stable = json.dumps(components, sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(stable.encode("utf-8")).hexdigest()
        return f"IDEMP-{digest[:32]}", scope

    def mirror_categories(self, category: str, record: Mapping[str, Any]) -> List[Tuple[str, Dict[str, Any]]]:
        # Evaluate from the already stamped record without incrementing ledger again.
        row = {
            "timestamp": _now(),
            "truth_id": _norm(record.get("truth_id")),
            "correlation_id": _norm(record.get("correlation_id")),
            "source_category": category,
            "instrument": _norm(record.get("instrument") or record.get("symbol") or record.get("underlying")).upper(),
            "idempotency_key": _norm(record.get("idempotency_key")),
            "idempotency_scope": _norm(record.get("idempotency_scope")),
            "dedupe_status": _norm(record.get("dedupe_status")),
            "dedupe_action": _norm(record.get("dedupe_action")),
            "dedupe_score": record.get("dedupe_score", ""),
            "dedupe_reason": _norm(record.get("dedupe_reason")),
            "seen_count": record.get("dedupe_seen_count", ""),
            "duplicate_count": record.get("duplicate_count", ""),
            "dedupe_window_seconds": record.get("dedupe_window_seconds", self.dedupe_window_seconds),
            "truth_layer": IDEMPOTENCY_TRUTH_LAYER,
            "idempotency_contract_version": IDEMPOTENCY_DEDUP_VERSION,
            "duplicate_guard_contract": "same signal/order/alert/report intent must preserve one idempotency_key; duplicate critical order/execution intents must block before broker routing.",
            "order_submission_lock_contract": "order submission requires a stable idempotency key and an execution lock; retries must reuse the same key instead of creating new orders.",
            "same_symbol_open_trade_guard": "same-symbol/same-strategy duplicate trades remain blocked unless an explicit central truth override exists.",
            "fake_dummy_data": False,
            "dynamic_data_only": True,
        }
        rows: List[Tuple[str, Dict[str, Any]]] = [("unified_idempotency_dedup_truth", row), ("unified_idempotency_dedup_status", row)]
        if str(row.get("dedupe_status", "")).upper() not in {"IDEMPOTENCY_UNIQUE", "DUPLICATE_VISIBLE_ONLY"}:
            rows.append(("unified_idempotency_dedup_violations", {**row, "status": "IDEMPOTENCY_DEDUP_VIOLATION", "action": row.get("dedupe_action"), "reason": row.get("dedupe_reason")}))
        return rows

    def _scope(self, category: str, record: Mapping[str, Any]) -> str:
        c = str(category or "").lower()
        if any(token in c for token in ("order", "execution", "broker")):
            return "ORDER_EXECUTION_INTENT"
        if "alert" in c or "telegram" in c or "notification" in c:
            return "ALERT_DELIVERY_INTENT"
        if "report" in c or "excel" in c or "dashboard_export" in c:
            return "REPORT_EXPORT_INTENT"
        if "signal" in c or "candidate" in c:
            return "STRATEGY_SIGNAL_INTENT"
        if "decision" in c or record.get("decision_id"):
            return "DECISION_INTENT"
        return "SHARED_TRUTH_ROW"

    def _load(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        try:
            if self.state_path.exists():
                data = json.loads(self.state_path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    self._ledger = {str(k): dict(v) for k, v in data.items() if isinstance(v, dict)}
        except Exception:
            self._ledger = {}

    def _mark_dirty(self, force: bool = False) -> None:
        self._dirty_records += 1
        if self.persist_mode == "immediate" or force or self._dirty_records >= self.flush_every_records:
            self._save()
            self._dirty_records = 0

    def flush(self) -> None:
        if self._dirty_records:
            self._save()
            self._dirty_records = 0

    def _save(self) -> None:
        try:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            # Keep the ledger bounded so long dashboard sessions do not create an
            # unbounded state file.  The newest records are retained.
            if len(self._ledger) > 5000:
                items = sorted(self._ledger.items(), key=lambda kv: str(kv[1].get("last_seen_at", "")))[-5000:]
                self._ledger = dict(items)
            self.state_path.write_text(json.dumps(self._ledger, indent=2, sort_keys=True), encoding="utf-8")
        except Exception:
            pass

    def _get(self, key: str, default: Any = None) -> Any:
        try:
            return self.settings.get(key, default)
        except Exception:
            return default
