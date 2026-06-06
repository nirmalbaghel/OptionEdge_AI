from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any, Dict, Iterable, List, Mapping, Tuple

from optionedge_ai.contracts.models import SCHEMA_VERSION

IDENTITY_CORRELATION_VERSION = "11.28.58"
IDENTITY_TRUTH_LAYER = "IDENTITY_CORRELATION_TRUTH"

IDENTITY_FIELDS: Tuple[str, ...] = (
    "truth_id",
    "correlation_id",
    "scan_id",
    "decision_id",
    "signal_id",
    "trade_id",
    "order_id",
    "broker_order_id",
    "position_id",
    "alert_id",
    "report_id",
    "snapshot_id",
    "market_snapshot_id",
    "option_chain_snapshot_id",
    "execution_id",
    "risk_approval_id",
)

ALIASES: Mapping[str, Tuple[str, ...]] = {
    "scan_id": ("scan_id", "scanner_id", "scan_run_id", "cycle_id", "run_id"),
    "decision_id": ("decision_id", "decision.id", "decision_uid", "decision_uuid"),
    "signal_id": ("signal_id", "setup_id", "strategy_signal_id", "signal_uid"),
    "trade_id": ("trade_id", "position_trade_id", "parent_trade_id"),
    "order_id": ("order_id", "system_order_id", "kite_order_id", "oms_order_id"),
    "broker_order_id": ("broker_order_id", "broker_order_no", "exchange_order_id", "kite_order_id"),
    "position_id": ("position_id", "broker_position_id", "open_position_id"),
    "alert_id": ("alert_id", "notification_id", "telegram_message_id", "popup_id"),
    "report_id": ("report_id", "excel_report_id", "dashboard_report_id", "export_id"),
    "snapshot_id": ("snapshot_id", "market_snapshot_id", "option_chain_snapshot_id", "data_snapshot_id"),
    "market_snapshot_id": ("market_snapshot_id", "snapshot_id", "market_data_snapshot_id"),
    "option_chain_snapshot_id": ("option_chain_snapshot_id", "chain_snapshot_id", "option_snapshot_id"),
    "execution_id": ("execution_id", "execution_plan_id", "execution_intent_id"),
    "risk_approval_id": ("risk_approval_id", "capital_approval_id", "risk_id"),
}

CATEGORY_REQUIRED: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("decision", ("decision_id", "snapshot_id")),
    ("signal", ("signal_id", "decision_id")),
    ("order", ("decision_id", "trade_id", "order_id")),
    ("execution", ("decision_id", "trade_id", "order_id")),
    ("broker", ("trade_id", "broker_order_id")),
    ("position", ("trade_id", "position_id")),
    ("alert", ("decision_id", "alert_id")),
    ("telegram", ("decision_id", "alert_id")),
    ("report", ("report_id", "truth_id")),
    ("excel", ("report_id", "truth_id")),
    ("pnl", ("trade_id", "position_id")),
)


def _first(*values: Any, default: str = "") -> str:
    for value in values:
        if value not in (None, "", "None", "null"):
            return str(value)
    return default


def _norm(value: Any) -> str:
    v = str(value or "").strip()
    return "" if v.upper() in {"NONE", "NULL", "NAN"} else v


@dataclass(frozen=True)
class IdentityCorrelationResult:
    timestamp: str
    truth_id: str
    correlation_id: str
    identity_status: str
    identity_action: str
    identity_score: float
    identity_reason: str
    identity_fields_present: str
    identity_fields_missing: str
    identity_chain: str
    identity_contract_version: str = IDENTITY_CORRELATION_VERSION
    truth_layer: str = IDENTITY_TRUTH_LAYER
    no_orphan_event_contract: str = "Every event reused by decision, dashboard, Excel/report, alert or audit must carry truth_id/correlation_id and the relevant domain IDs."
    replay_trace_contract: str = "Replay must trace scan -> signal -> decision -> trade -> order -> broker -> position -> alert -> report using this identity chain."
    fake_dummy_data: bool = False
    dynamic_data_only: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class UnifiedIdentityCorrelationAuthority:
    """Central identity/correlation truth for decision/dashboard/report/alert/audit rows.

    This authority does not invent fake domain identifiers.  It normalizes aliases,
    generates only infrastructure-level correlation/truth ids where missing, and
    marks missing domain IDs explicitly so hard enforcement/audit can reason about
    orphan events instead of silently losing traceability.
    """

    def extract_identity(self, category: str, record: Mapping[str, Any]) -> Dict[str, str]:
        identity: Dict[str, str] = {}
        for field in IDENTITY_FIELDS:
            if field in {"truth_id", "correlation_id"}:
                continue
            aliases = ALIASES.get(field, (field,))
            identity[field] = self._lookup(record, aliases)
        instrument = _first(record.get("instrument"), record.get("symbol"), record.get("underlying"), default="").upper()
        if instrument:
            identity["instrument"] = instrument
        # Preserve existing ids first.
        existing_truth = _norm(record.get("truth_id"))
        existing_corr = _norm(record.get("correlation_id"))
        identity["correlation_id"] = existing_corr or self.build_correlation_id(category, {**record, **identity})
        identity["truth_id"] = existing_truth or self.build_truth_id(category, {**record, **identity})
        return identity

    def stamp_record(self, category: str, record: Dict[str, Any]) -> Dict[str, Any]:
        r = dict(record)
        identity = self.extract_identity(category, r)
        r.update({k: v for k, v in identity.items() if v})
        result = self.evaluate(category, r)
        r.setdefault("truth_layer", IDENTITY_TRUTH_LAYER if category.startswith("unified_identity_") else r.get("truth_layer", ""))
        r["identity_contract_version"] = IDENTITY_CORRELATION_VERSION
        r["identity_status"] = result.identity_status
        r["identity_action"] = result.identity_action
        r["identity_score"] = result.identity_score
        r["identity_reason"] = result.identity_reason
        r["identity_fields_present"] = result.identity_fields_present
        r["identity_fields_missing"] = result.identity_fields_missing
        r["identity_chain"] = result.identity_chain
        r["no_orphan_event_contract"] = result.no_orphan_event_contract
        r["replay_trace_contract"] = result.replay_trace_contract
        return r

    def evaluate(self, category: str, record: Mapping[str, Any]) -> IdentityCorrelationResult:
        identity = self.extract_identity(category, record)
        required = self.required_fields_for_category(category)
        present = [f for f in IDENTITY_FIELDS if _norm(identity.get(f) or record.get(f))]
        missing_required = [f for f in required if not _norm(identity.get(f) or record.get(f))]
        # Basic shared rows must at least have truth/correlation/snapshot or decision/trade linkage.
        core_ok = bool(identity.get("truth_id")) and bool(identity.get("correlation_id"))
        domain_link_count = sum(1 for f in ("scan_id", "decision_id", "signal_id", "trade_id", "order_id", "broker_order_id", "position_id", "alert_id", "report_id", "snapshot_id") if _norm(identity.get(f) or record.get(f)))
        if not core_ok:
            status, action, score, reason = "IDENTITY_UNLINKED", "WAIT", 0.0, "Missing truth_id/correlation_id."
        elif missing_required:
            status, action, score, reason = "IDENTITY_PARTIAL", "WAIT", max(45.0, 80.0 - len(missing_required) * 10.0), "Missing required correlation IDs: " + ",".join(missing_required)
        elif domain_link_count < 2 and not category.startswith("unified_"):
            status, action, score, reason = "IDENTITY_WEAK", "WAIT", 70.0, "Only minimal correlation identifiers are present; event is visible but weak for replay."
        else:
            status, action, score, reason = "IDENTITY_LINKED", "ALLOW", 100.0, "Event is linked through unified identity/correlation truth."
        return IdentityCorrelationResult(
            timestamp=str(record.get("timestamp") or record.get("logged_at") or datetime.now().isoformat(timespec="seconds")),
            truth_id=str(identity.get("truth_id") or "NO_TRUTH_ID"),
            correlation_id=str(identity.get("correlation_id") or "NO_CORRELATION_ID"),
            identity_status=status,
            identity_action=action,
            identity_score=round(float(score), 2),
            identity_reason=reason,
            identity_fields_present="|".join(present),
            identity_fields_missing="|".join(missing_required),
            identity_chain=self.identity_chain(identity),
        )

    def mirror_categories(self, category: str, record: Mapping[str, Any]) -> List[Tuple[str, Dict[str, Any]]]:
        if category.startswith("unified_identity_"):
            return []
        result = self.evaluate(category, record).to_dict()
        base = {k: record.get(k, "") for k in ("instrument", "decision_id", "trade_id", "snapshot_id", "source_category", "truth_layer")}
        row = {**base, **result, "source_category": category, "status": result["identity_status"], "action": result["identity_action"], "reason": result["identity_reason"]}
        rows = [("unified_identity_correlation_truth", row), ("unified_identity_correlation_status", row)]
        if result["identity_status"] != "IDENTITY_LINKED":
            rows.append(("unified_identity_correlation_violations", {**row, "status": "IDENTITY_CORRELATION_VIOLATION", "action": "WAIT", "reason": result["identity_reason"]}))
        return rows

    def required_fields_for_category(self, category: str) -> Tuple[str, ...]:
        c = str(category or "").lower()
        required: List[str] = []
        for token, fields in CATEGORY_REQUIRED:
            if token in c:
                for f in fields:
                    if f not in required:
                        required.append(f)
        # Unified categories carry truth/correlation ids, but do not require a trade/order if none exists.
        if c.startswith("unified_"):
            return ("truth_id", "correlation_id")
        return tuple(required)

    def build_correlation_id(self, category: str, record: Mapping[str, Any]) -> str:
        basis = self._basis(record, include_category=False)
        if not basis:
            basis = f"{category}|{record.get('timestamp') or record.get('logged_at') or datetime.now().date()}"
        return "COR-" + hashlib.sha256(basis.encode("utf-8", errors="ignore")).hexdigest()[:18].upper()

    def build_truth_id(self, category: str, record: Mapping[str, Any]) -> str:
        basis = self._basis(record, include_category=False)
        if not basis:
            basis = f"{category}|{record.get('timestamp') or record.get('logged_at') or datetime.now().date()}"
        return "UTH-" + hashlib.sha256(basis.encode("utf-8", errors="ignore")).hexdigest()[:18].upper()

    def identity_chain(self, identity: Mapping[str, Any]) -> str:
        parts = []
        for f in ("scan_id", "signal_id", "decision_id", "trade_id", "order_id", "broker_order_id", "position_id", "alert_id", "report_id"):
            v = _norm(identity.get(f))
            if v:
                parts.append(f"{f}={v}")
        return " -> ".join(parts) if parts else "NO_DOMAIN_CHAIN"

    def _basis(self, record: Mapping[str, Any], *, include_category: bool = False) -> str:
        fields = ["scan_id", "signal_id", "decision_id", "trade_id", "order_id", "broker_order_id", "position_id", "snapshot_id", "market_snapshot_id", "option_chain_snapshot_id", "instrument", "symbol"]
        values = [str(record.get(f) or "") for f in fields if _norm(record.get(f)) and not str(record.get(f)).startswith("NO_")]
        if include_category:
            values.insert(0, str(record.get("source_category") or ""))
        return "|".join(values)

    def _lookup(self, record: Mapping[str, Any], aliases: Iterable[str]) -> str:
        for alias in aliases:
            if alias in record and _norm(record.get(alias)):
                return _norm(record.get(alias))
            cur: Any = record
            ok = True
            for part in str(alias).split("."):
                if isinstance(cur, Mapping) and part in cur:
                    cur = cur[part]
                else:
                    ok = False
                    break
            if ok and _norm(cur):
                return _norm(cur)
        return ""
