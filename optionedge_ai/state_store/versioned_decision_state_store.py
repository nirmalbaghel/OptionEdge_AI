from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from types import MappingProxyType
from typing import Any, Mapping
import copy
import threading
import time
import uuid

from optionedge_ai.state_store.readiness_promotion import ReadinessPromotionGate
from optionedge_ai.state_store.versioned_layer_store import PROFESSIONAL_STATE_LAYERS, VersionedStateLayerStore


@dataclass(frozen=True)
class VersionedDecisionStateRecord:
    symbol: str
    version: str
    prepared_state: Mapping[str, Any]
    created_at: str
    created_monotonic: float
    expires_at_monotonic: float
    source: str
    producer_stage: str
    bundle: Any = None
    schema_version: str = "versioned_decision_state.v1"
    diagnostics: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "prepared_state", MappingProxyType(dict(self.prepared_state or {})))
        object.__setattr__(self, "diagnostics", MappingProxyType(dict(self.diagnostics or {})))

    def is_fresh(self, now: float | None = None) -> bool:
        return (time.monotonic() if now is None else float(now)) <= self.expires_at_monotonic

    def age_ms(self, now: float | None = None) -> float:
        current = time.monotonic() if now is None else float(now)
        return round(max(0.0, (current - self.created_monotonic) * 1000.0), 3)

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "version": self.version,
            "prepared_state": dict(self.prepared_state),
            "created_at": self.created_at,
            "created_monotonic": self.created_monotonic,
            "expires_at_monotonic": self.expires_at_monotonic,
            "source": self.source,
            "producer_stage": self.producer_stage,
            "bundle_present": self.bundle is not None,
            "schema_version": self.schema_version,
            "diagnostics": dict(self.diagnostics),
        }


class VersionedDecisionStateStore:
    """Thread-safe prepared-state store for decision snapshot reads.

    The store is deliberately broker-agnostic. Warm-path producers publish
    already prepared quote/chain/candle/feature/risk/broker-truth versions here;
    decision code reads a small immutable state map through the
    SnapshotReadService protocol. Publishing can use current runtime bundles as a
    compatibility source while the hot path migrates to fully external state
    preparation.
    """

    def __init__(self, *, default_ttl_ms: float = 15000.0, max_records: int = 32) -> None:
        self.default_ttl_ms = max(1.0, float(default_ttl_ms or 15000.0))
        self.max_records = max(1, int(max_records or 32))
        self._lock = threading.RLock()
        self._records: dict[str, VersionedDecisionStateRecord] = {}
        self._publish_count = 0
        self._read_count = 0
        self._read_hit_count = 0
        self._read_miss_count = 0
        self._expired_count = 0
        self._pinned_versions: set[str] = set()
        self._readiness_promotion_gate = ReadinessPromotionGate()
        self.layer_store = VersionedStateLayerStore(default_ttl_ms=self.default_ttl_ms)

    def publish_prepared_state(
        self,
        *,
        symbol: str,
        prepared_state: Mapping[str, Any],
        bundle: Any = None,
        ttl_ms: float | None = None,
        source: str = "UNKNOWN",
        producer_stage: str = "UNKNOWN",
        diagnostics: Mapping[str, Any] | None = None,
    ) -> VersionedDecisionStateRecord:
        now = time.monotonic()
        ttl = self.default_ttl_ms if ttl_ms is None else max(1.0, float(ttl_ms or self.default_ttl_ms))
        key = self._key(symbol)
        state = copy.deepcopy(dict(prepared_state or {}))
        promotion = self._readiness_promotion_gate.evaluate(state)
        state["trade_readiness_promotion"] = promotion.to_dict()
        state.setdefault("trade_readiness_state", promotion.state)
        state["missing_layers"] = list(dict.fromkeys([*_strings(state.get("missing_layers")), *promotion.missing_layers]))
        state["hard_block_layers"] = list(dict.fromkeys([*_strings(state.get("hard_block_layers")), *promotion.hard_block_layers]))
        state["degraded_layers"] = list(dict.fromkeys([*_strings(state.get("degraded_layers")), *promotion.degraded_layers]))
        state["reason_codes"] = list(dict.fromkeys([*_strings(state.get("reason_codes") or state.get("reasons")), *promotion.reason_codes]))
        version = str(state.get("snapshot_id") or state.get("decision_id") or f"VDS-{uuid.uuid4().hex[:12]}")
        source_summary = dict(state.get("data_source_summary", {}) or {})
        source_summary.setdefault("versioned_state_store", "PUBLISHED")
        source_summary.setdefault("producer_stage", producer_stage)
        source_summary.setdefault("producer_source", source)
        source_summary.setdefault("hot_path_read_contract", "SNAPSHOT_READ_FROM_VERSIONED_STATE")
        state["data_source_summary"] = source_summary
        layer_publish_manifest = self.layer_store.publish_layers_from_prepared_state(
            symbol=key,
            prepared_state=state,
            ttl_ms=ttl,
            source=source,
        )
        state["versioned_layer_store_manifest"] = layer_publish_manifest
        state.setdefault("snapshot_consistency_status", "PUBLISH_PENDING_READ_MANIFEST")
        record = VersionedDecisionStateRecord(
            symbol=key,
            version=version,
            prepared_state=state,
            created_at=datetime.now().isoformat(timespec="milliseconds"),
            created_monotonic=now,
            expires_at_monotonic=now + ttl / 1000.0,
            source=str(source or "UNKNOWN"),
            producer_stage=str(producer_stage or "UNKNOWN"),
            bundle=bundle,
            diagnostics=dict(diagnostics or {}),
        )
        with self._lock:
            self._records[key] = record
            self._publish_count += 1
            self._evict_if_needed()
        return record

    def read_prepared_state(self, symbol: str) -> Mapping[str, Any] | None:
        started = time.perf_counter()
        key = self._key(symbol)
        with self._lock:
            self._read_count += 1
            record = self._records.get(key)
            if record is None:
                self._read_miss_count += 1
                return None
            if not record.is_fresh():
                self._expired_count += 1
                self._read_miss_count += 1
                self._records.pop(key, None)
                return None
            self._read_hit_count += 1
            state = copy.deepcopy(dict(record.prepared_state))
        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 3)
        record_age_ms = record.age_ms()
        freshness_ages = _freshness_ages_with_store_age(state.get("freshness_ages_ms") or state.get("freshness"), record_age_ms)
        freshness_ages["versioned_state_age_ms"] = record_age_ms
        state["freshness_ages_ms"] = freshness_ages
        state["_versioned_state_store"] = {
            "status": "HIT",
            "version": record.version,
            "source": record.source,
            "producer_stage": record.producer_stage,
            "age_ms": record_age_ms,
            "read_latency_ms": elapsed_ms,
            "hot_path_read_contract": "SNAPSHOT_READ_FROM_VERSIONED_STATE",
        }
        source_summary = dict(state.get("data_source_summary", {}) or {})
        source_summary["versioned_state_store"] = "HIT"
        source_summary["versioned_state_age_ms"] = record_age_ms
        source_summary["versioned_state_read_latency_ms"] = elapsed_ms
        source_summary["hot_path_read_contract"] = "SNAPSHOT_READ_FROM_VERSIONED_STATE"
        layer_manifest = self.layer_store.build_snapshot_manifest(
            key,
            required_layers=PROFESSIONAL_STATE_LAYERS,
            expected_versions=state.get("state_versions") if isinstance(state.get("state_versions"), dict) else {},
        )
        state["versioned_layer_store_manifest"] = layer_manifest
        state["snapshot_consistency_status"] = layer_manifest.get("snapshot_consistency_status", "UNKNOWN")
        source_summary["versioned_layer_store"] = "HIT"
        source_summary["versioned_layer_read_latency_ms"] = layer_manifest.get("read_latency_ms", 0.0)
        source_summary["snapshot_consistency_status"] = state["snapshot_consistency_status"]
        source_summary["versioned_layer_hot_path_contract"] = layer_manifest.get(
            "hot_path_read_contract",
            "SNAPSHOT_READ_FROM_VERSIONED_STATE_LAYERS",
        )
        state["data_source_summary"] = source_summary
        return state

    def read_bundle(self, symbol: str) -> Any | None:
        key = self._key(symbol)
        with self._lock:
            record = self._records.get(key)
            if record is None or not record.is_fresh():
                if record is not None:
                    self._expired_count += 1
                    self._records.pop(key, None)
                return None
            return record.bundle

    def invalidate(self, symbol: str, *, reason: str = "") -> bool:
        key = self._key(symbol)
        with self._lock:
            existed = key in self._records
            self._records.pop(key, None)
            if reason:
                self._expired_count += 1
            return existed

    def pin_snapshot(self, snapshot_id_or_version: str, *, reason: str = "") -> None:
        value = str(snapshot_id_or_version or "").strip()
        if not value:
            return
        with self._lock:
            self._pinned_versions.add(value)

    def unpin_snapshot(self, snapshot_id_or_version: str) -> None:
        value = str(snapshot_id_or_version or "").strip()
        if not value:
            return
        with self._lock:
            self._pinned_versions.discard(value)

    def metrics(self) -> dict[str, Any]:
        with self._lock:
            return {
                "versioned_state_records": len(self._records),
                "versioned_state_publish_count": self._publish_count,
                "versioned_state_read_count": self._read_count,
                "versioned_state_read_hit_count": self._read_hit_count,
                "versioned_state_read_miss_count": self._read_miss_count,
                "versioned_state_expired_count": self._expired_count,
                "versioned_state_pinned_count": len(self._pinned_versions),
                "versioned_state_pinned_versions": sorted(self._pinned_versions),
                "versioned_state_symbols": sorted(self._records.keys()),
                "hot_path_read_contract": "SNAPSHOT_READ_FROM_VERSIONED_STATE",
                "versioned_layer_store": self.layer_store.metrics(),
            }

    def _evict_if_needed(self) -> None:
        if len(self._records) <= self.max_records:
            return
        evictable = [(key, record) for key, record in self._records.items() if record.version not in self._pinned_versions]
        oldest = sorted(evictable, key=lambda kv: kv[1].created_monotonic)
        for key, _record in oldest[: max(0, len(self._records) - self.max_records)]:
            self._records.pop(key, None)

    def _key(self, symbol: str) -> str:
        return str(symbol or "UNKNOWN").upper().strip()


def _strings(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [x.strip() for x in value.replace("|", ",").split(",") if x.strip()]
    if isinstance(value, (list, tuple, set)):
        return [str(x) for x in value if str(x)]
    return [str(value)]


def _freshness_ages_with_store_age(value: Any, store_age_ms: float) -> dict[str, Any]:
    freshness = dict(value or {}) if isinstance(value, Mapping) else {}
    adjusted: dict[str, Any] = {}
    for key, item in freshness.items():
        if _is_age_key(str(key)) and _is_number(item):
            adjusted[str(key)] = round(float(item) + float(store_age_ms), 3)
        else:
            adjusted[str(key)] = item
    return adjusted


def _is_age_key(key: str) -> bool:
    normalized = key.strip().lower()
    return normalized.endswith("_age_ms") or normalized.endswith("_age") or normalized in {
        "quote",
        "selected_leg",
        "option_chain",
        "candles",
        "candle_5m",
        "position",
        "broker_truth",
    }


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)
