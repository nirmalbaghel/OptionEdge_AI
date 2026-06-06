from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Dict, Iterable, List, Mapping, MutableMapping, Sequence, Tuple

from optionedge_ai.contracts.models import SCHEMA_VERSION as BASE_SCHEMA_VERSION
from optionedge_ai.unified_truth.unified_truth_publish import UnifiedTruthPublishClassifier

SCHEMA_CONTRACT_VERSION = "11.28.57"
SCHEMA_TRUTH_LAYER = "SCHEMA_CONTRACT_TRUTH"

# Canonical names used by central truth readers.  Legacy names remain preserved,
# but reusable data must expose the canonical key so dashboard/report/decision do
# not each guess different spellings.
FIELD_ALIASES: Mapping[str, Tuple[str, ...]] = {
    "timestamp": ("logged_at", "created_at", "event_time", "time", "datetime"),
    "instrument": ("symbol", "underlying", "selected_symbol", "metadata.instrument"),
    "expiry": ("expiry_date", "option_expiry", "contract_expiry"),
    "strike": ("strike_price", "selected_strike"),
    "option_type": ("type", "right", "cp", "ce_pe"),
    "ltp": ("last_price", "last_traded_price", "price"),
    "bid": ("best_bid", "bid_price"),
    "ask": ("best_ask", "ask_price", "offer", "offer_price"),
    "oi": ("open_interest", "openInterest"),
    "oi_change": ("change_in_oi", "oi_chg", "oi_change_abs"),
    "oi_change_pct": ("oi_change_percent", "oi_change_percentage", "oi_chg_pct", "oi_change_%"),
    "call_oi_change_pct": ("ce_oi_change_pct", "call_oi_change_percent", "call_oi_change_percentage", "ce_oi_chg_pct"),
    "put_oi_change_pct": ("pe_oi_change_pct", "put_oi_change_percent", "put_oi_change_percentage", "pe_oi_chg_pct"),
    "iv": ("implied_volatility", "implied_volatility_pct"),
    "call_iv": ("ce_iv", "call_implied_volatility"),
    "put_iv": ("pe_iv", "put_implied_volatility"),
    "delta": ("option_delta",),
    "gamma": ("option_gamma",),
    "theta": ("option_theta",),
    "vega": ("option_vega",),
    "rho": ("option_rho",),
    "truth_layer": ("layer",),
    "schema_version": ("schema", "contract_version"),
}

COMMON_REQUIRED: Tuple[str, ...] = ("schema_version", "truth_id", "truth_layer", "decision_id", "trade_id", "snapshot_id", "log_category")
LAYER_REQUIRED: Mapping[str, Tuple[str, ...]] = {
    "TIME_CLOCK_TRUTH": ("unified_timestamp_utc", "unified_timestamp_local", "business_date"),
    "INSTRUMENT_MASTER_TRUTH": ("instrument",),
    "MARKET_SESSION_TRUTH": ("market_session_state",),
    "CANDLE_MTF_TRUTH": ("instrument",),
    "MARKET_DATA_TRUTH": ("instrument",),
    "OPTION_CHAIN_DATA_TRUTH": ("instrument",),
    "STRATEGY_SIGNAL_TRUTH": ("instrument",),
    "AI_PREDICTION_TRUTH": ("instrument",),
    "DECISION_EXPLANATION_TRUTH": ("decision_id",),
    "RISK_CAPITAL_TRUTH": ("decision_id",),
    "BROKER_POSITION_TRUTH": ("instrument",),
    "EXECUTION_LIFECYCLE_TRUTH": ("decision_id",),
    "PNL_TRUTH": ("decision_id",),
    "ALERT_EVENT_TRUTH": ("truth_id",),
    "REPORT_EXCEL_TRUTH": ("truth_id",),
    "CONFIG_RUNTIME_TRUTH": ("truth_id",),
    "CONFIG_SNAPSHOT_TRUTH": ("truth_id", "config_snapshot_id", "config_snapshot_hash"),
    "AUDIT_REPLAY_TRUTH": ("truth_id",),
    "COMMON_DATA_QUALITY_GATE": ("truth_id",),
    "IDEMPOTENCY_DEDUP_TRUTH": ("truth_id", "idempotency_key", "dedupe_status"),
}

OPTION_CHAIN_ROW_CATEGORIES = {
    "option_chain",
    "option_chain_snapshot",
    "option_chain_ticks",
    "option_quotes",
    "live_option_chain",
    "kite_option_chain",
    "broker_option_chain",
    "kite_quotes",
    "option_quote_snapshot",
}
OPTION_CHAIN_ROW_REQUIRED = ("instrument", "expiry", "strike")


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _first(row: Mapping[str, Any], keys: Sequence[str]) -> Any:
    for key in keys:
        if "." in key:
            cur: Any = row
            ok = True
            for part in key.split("."):
                if isinstance(cur, Mapping) and part in cur:
                    cur = cur[part]
                else:
                    ok = False
                    break
            if ok and cur not in (None, "", "None", "null"):
                return cur
        elif row.get(key) not in (None, "", "None", "null"):
            return row.get(key)
    return None


def _join(values: Iterable[Any]) -> str:
    return ", ".join(str(v) for v in values if v not in (None, ""))


@dataclass(frozen=True)
class SchemaContractResult:
    schema_version: str
    timestamp: str
    truth_id: str
    truth_layer: str
    source_category: str
    contract_status: str
    contract_action: str
    contract_score: float
    contract_reason: str
    canonical_schema_version: str
    schema_contract_version: str = SCHEMA_CONTRACT_VERSION
    schema_truth_layer: str = SCHEMA_TRUTH_LAYER
    aliases_applied: str = ""
    missing_required_fields: str = ""
    unknown_contract_fields: str = ""
    deprecated_fields_seen: str = ""
    backward_compatibility_mode: str = "ALIAS_CANONICALIZATION"
    strict_field_contract: str = "Shared rows must expose canonical field names before decision/dashboard/Excel/alert/audit reuse."
    fake_dummy_data: bool = False
    dynamic_data_only: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class UnifiedSchemaContractRegistry:
    """Versioned schema/field contract for unified truth data.

    This is intentionally central and non-throwing at publish time: it fixes
    compatible legacy aliases, stamps validation status, and emits contract rows
    for dashboard/Excel/audit.  Hard enforcement can then fail closed when the
    SCHEMA_CONTRACT_TRUTH layer is missing or invalid, without every specialist
    module inventing a different field naming convention.
    """

    def __init__(self) -> None:
        self.classifier = UnifiedTruthPublishClassifier()

    def canonicalize_record(self, category: str, record: Mapping[str, Any]) -> Tuple[Dict[str, Any], SchemaContractResult]:
        r: Dict[str, Any] = dict(record)
        aliases_applied: List[str] = []
        deprecated_seen: List[str] = []

        for canonical, aliases in FIELD_ALIASES.items():
            current = r.get(canonical)
            alias_value = _first(r, aliases)
            if current in (None, "", "None", "null") and alias_value not in (None, "", "None", "null"):
                r[canonical] = alias_value
                source_alias = next((a for a in aliases if _first(r, (a,)) not in (None, "", "None", "null")), aliases[0])
                aliases_applied.append(f"{source_alias}->{canonical}")
            for alias in aliases:
                if _first(r, (alias,)) not in (None, "", "None", "null"):
                    deprecated_seen.append(alias)

        # Keep schema lineage explicit: system schema and schema-contract schema are different.
        r.setdefault("schema_version", BASE_SCHEMA_VERSION)
        r.setdefault("log_category", category)
        r.setdefault("fake_dummy_data", False)
        r.setdefault("dynamic_data_only", True)
        r.setdefault("canonical_schema_version", BASE_SCHEMA_VERSION)
        r.setdefault("schema_contract_version", SCHEMA_CONTRACT_VERSION)
        r.setdefault("schema_contract_truth_layer", SCHEMA_TRUTH_LAYER)

        layer = str(r.get("truth_layer") or self.classifier.classify(category, r) or "UNKNOWN_TRUTH_LAYER")
        r["truth_layer"] = layer
        truth_id = str(r.get("truth_id") or self.classifier.build_truth_id(category, r))
        r["truth_id"] = truth_id

        missing = self._missing_required(category, layer, r)
        unknown = self._unknown_contract_fields(layer, r)
        status = "SCHEMA_CONTRACT_VALID" if not missing else "SCHEMA_CONTRACT_INVALID"
        action = "ALLOW" if not missing else "NO_TRADE"
        score = 100.0 if not missing else max(0.0, 100.0 - (len(missing) * 20.0))
        reason = "Schema contract valid; canonical fields available for central consumers." if not missing else "Missing required canonical fields: " + _join(missing)

        r["schema_contract_status"] = status
        r["schema_contract_action"] = action
        r["schema_contract_score"] = score
        r["schema_contract_reason"] = reason
        r["schema_aliases_applied"] = _join(aliases_applied)
        r["schema_deprecated_fields_seen"] = _join(sorted(set(deprecated_seen)))
        r["schema_missing_required_fields"] = _join(missing)
        r["schema_unknown_contract_fields"] = _join(unknown[:40])
        r["schema_contract_enforced"] = True
        r["schema_backward_compatibility_mode"] = "ALIAS_CANONICALIZATION"

        return r, SchemaContractResult(
            schema_version=str(r.get("schema_version") or BASE_SCHEMA_VERSION),
            timestamp=str(r.get("timestamp") or r.get("logged_at") or _now()),
            truth_id=truth_id,
            truth_layer=layer,
            source_category=category,
            contract_status=status,
            contract_action=action,
            contract_score=score,
            contract_reason=reason,
            canonical_schema_version=str(r.get("canonical_schema_version") or BASE_SCHEMA_VERSION),
            aliases_applied=_join(aliases_applied),
            missing_required_fields=_join(missing),
            unknown_contract_fields=_join(unknown[:40]),
            deprecated_fields_seen=_join(sorted(set(deprecated_seen))),
        )

    def build_schema_layer(self, base: Mapping[str, Any], status: str = "LIVE_FULL", reason: str = "Schema contract available") -> Dict[str, Any]:
        return {
            **dict(base),
            "layer": SCHEMA_TRUTH_LAYER,
            "truth_layer": SCHEMA_TRUTH_LAYER,
            "status": status,
            "approved": status in {"LIVE_FULL", "SCHEMA_CONTRACT_VALID"},
            "score": 100.0 if status in {"LIVE_FULL", "SCHEMA_CONTRACT_VALID"} else 0.0,
            "action": "ALLOW" if status in {"LIVE_FULL", "SCHEMA_CONTRACT_VALID"} else "NO_TRADE",
            "reason": reason,
            "schema_contract_version": SCHEMA_CONTRACT_VERSION,
            "canonical_schema_version": BASE_SCHEMA_VERSION,
            "strict_field_contract": "All shared rows must validate against versioned canonical field contracts before central read/enforcement.",
            "backward_compatibility_mode": "ALIAS_CANONICALIZATION",
            "diagnostics": {
                "schema_contract_version": SCHEMA_CONTRACT_VERSION,
                "canonical_schema_version": BASE_SCHEMA_VERSION,
                "contract_layer": SCHEMA_TRUTH_LAYER,
            },
        }

    def mirror_categories(self, category: str, normalized: Mapping[str, Any], result: SchemaContractResult) -> List[Tuple[str, Dict[str, Any]]]:
        if category.startswith("unified_schema_") or category in {"unified_schema_contract_truth", "unified_schema_contract_status", "unified_schema_contract_violations"}:
            return []
        row = result.to_dict()
        rows: List[Tuple[str, Dict[str, Any]]] = [
            ("unified_schema_contract_truth", row),
            ("unified_schema_contract_status", {**row, "status": result.contract_status, "action": result.contract_action, "reason": result.contract_reason}),
        ]
        if result.contract_status != "SCHEMA_CONTRACT_VALID":
            rows.append(("unified_schema_contract_violations", {**row, "status": "SCHEMA_CONTRACT_VIOLATION", "action": "NO_TRADE", "reason": result.contract_reason}))
        return rows

    def _missing_required(self, category: str, layer: str, row: Mapping[str, Any]) -> List[str]:
        required: List[str] = list(COMMON_REQUIRED)
        required.extend(LAYER_REQUIRED.get(layer, ()))
        if category in OPTION_CHAIN_ROW_CATEGORIES:
            required.extend(OPTION_CHAIN_ROW_REQUIRED)
        # Unknown/system rows still need a contract but should not block due to lack of domain-specific fields.
        if layer in {"UNKNOWN_TRUTH_LAYER", "UNIFIED_TRUTH_ALREADY"}:
            required = list(COMMON_REQUIRED)
        missing: List[str] = []
        for field in dict.fromkeys(required):
            value = row.get(field)
            if value in (None, "", "None", "null"):
                missing.append(field)
        return missing

    def _unknown_contract_fields(self, layer: str, row: Mapping[str, Any]) -> List[str]:
        # This is observability-only.  Many dashboard/report rows are intentionally rich.
        known = set(COMMON_REQUIRED) | set(FIELD_ALIASES) | {
            "timestamp", "logged_at", "canonical_schema_version", "schema_contract_version", "schema_contract_truth_layer",
            "schema_contract_status", "schema_contract_action", "schema_contract_score", "schema_contract_reason",
            "schema_aliases_applied", "schema_deprecated_fields_seen", "schema_missing_required_fields",
            "schema_unknown_contract_fields", "schema_contract_enforced", "schema_backward_compatibility_mode",
            "truth_source_category", "truth_publish_mode", "truth_publish_status", "truth_consumer_contract",
            "no_private_data_contract", "fake_dummy_data", "dynamic_data_only", "time_authority",
            "unified_timestamp_utc", "unified_timestamp_local", "unified_epoch_ms", "exchange_timezone",
            "business_date", "market_session_state", "clock_drift_ms", "event_age_ms", "clock_drift_status",
            "freshness_status", "log_time_authority", "status", "action", "reason", "score", "mode", "stage",
            "source_category", "publish_mode", "publish_status", "consumer_contract", "no_silent_fallback_policy",
            "diagnostics", "metadata", "symbol",
        }
        known.update(LAYER_REQUIRED.get(layer, ()))
        known.update(OPTION_CHAIN_ROW_REQUIRED)
        unknown = [str(k) for k in row.keys() if str(k) not in known and not str(k).startswith("diagnostics.")]
        return unknown
