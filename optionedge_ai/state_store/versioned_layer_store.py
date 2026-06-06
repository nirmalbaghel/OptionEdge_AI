from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from types import MappingProxyType
from typing import Any, Mapping, Sequence
import copy
import threading
import time
import uuid


PROFESSIONAL_STATE_LAYERS: tuple[str, ...] = (
    "quote",
    "option_chain",
    "candles",
    "features",
    "risk",
    "position",
    "broker_truth",
)


@dataclass(frozen=True)
class VersionedLayerRecord:
    symbol: str
    layer: str
    version: str
    payload: Mapping[str, Any]
    created_at: str
    created_monotonic: float
    expires_at_monotonic: float
    source: str
    readiness_state: str = "UNKNOWN"
    freshness_age_ms: float = 0.0
    reason_codes: tuple[str, ...] = field(default_factory=tuple)
    schema_version: str = "versioned_state_layer.v1"

    def __post_init__(self) -> None:
        object.__setattr__(self, "payload", MappingProxyType(copy.deepcopy(dict(self.payload or {}))))
        object.__setattr__(self, "reason_codes", tuple(str(x) for x in self.reason_codes if str(x)))

    def is_fresh(self, now: float | None = None) -> bool:
        return (time.monotonic() if now is None else float(now)) <= self.expires_at_monotonic

    def age_ms(self, now: float | None = None) -> float:
        current = time.monotonic() if now is None else float(now)
        return round(max(0.0, (current - self.created_monotonic) * 1000.0), 3)

    def to_manifest_row(self, now: float | None = None) -> dict[str, Any]:
        return {
            "layer": self.layer,
            "version": self.version,
            "source": self.source,
            "readiness_state": self.readiness_state,
            "freshness_age_ms": self.freshness_age_ms,
            "record_age_ms": self.age_ms(now),
            "fresh": self.is_fresh(now),
            "reason_codes": list(self.reason_codes),
            "schema_version": self.schema_version,
        }

    def to_dict(self) -> dict[str, Any]:
        row = asdict(self)
        row["payload"] = dict(self.payload)
        row["reason_codes"] = list(self.reason_codes)
        return row


class VersionedStateLayerStore:
    """Small immutable layer store used by the warm path.

    Professional trading systems keep quote, chain, candle, feature, risk,
    position and broker-truth versions separately so a decision snapshot can
    prove consistency without rebuilding those layers. This store provides that
    evidence while keeping the decision hot path on memory-only reads.
    """

    def __init__(self, *, default_ttl_ms: float = 1000.0, max_records_per_layer: int = 8) -> None:
        self.default_ttl_ms = max(1.0, float(default_ttl_ms or 1000.0))
        self.max_records_per_layer = max(1, int(max_records_per_layer or 8))
        self._lock = threading.RLock()
        self._records: dict[tuple[str, str], list[VersionedLayerRecord]] = {}
        self._publish_count = 0
        self._read_count = 0
        self._read_hit_count = 0
        self._read_miss_count = 0
        self._expired_count = 0

    def publish_layer(
        self,
        *,
        symbol: str,
        layer: str,
        version: Any,
        payload: Mapping[str, Any] | None = None,
        ttl_ms: float | None = None,
        source: str = "UNKNOWN",
        readiness_state: str = "UNKNOWN",
        freshness_age_ms: float | None = None,
        reason_codes: Sequence[str] | None = None,
    ) -> VersionedLayerRecord:
        key = (self._key(symbol), self._layer(layer))
        now = time.monotonic()
        ttl = self.default_ttl_ms if ttl_ms is None else max(1.0, float(ttl_ms or self.default_ttl_ms))
        record = VersionedLayerRecord(
            symbol=key[0],
            layer=key[1],
            version=str(version or f"{key[1]}-{uuid.uuid4().hex[:10]}"),
            payload=dict(payload or {}),
            created_at=datetime.now().isoformat(timespec="milliseconds"),
            created_monotonic=now,
            expires_at_monotonic=now + ttl / 1000.0,
            source=str(source or "UNKNOWN"),
            readiness_state=str(readiness_state or "UNKNOWN").upper(),
            freshness_age_ms=round(float(freshness_age_ms or 0.0), 3),
            reason_codes=tuple(str(x) for x in (reason_codes or ()) if str(x)),
        )
        with self._lock:
            self._records.setdefault(key, []).append(record)
            self._publish_count += 1
            self._evict_key(key)
        return record

    def publish_layers_from_prepared_state(
        self,
        *,
        symbol: str,
        prepared_state: Mapping[str, Any],
        ttl_ms: float | None = None,
        source: str = "UNKNOWN",
    ) -> dict[str, Any]:
        state = dict(prepared_state or {})
        versions = _mapping(state.get("state_versions") or state.get("versions"))
        freshness = _mapping(state.get("freshness_ages_ms") or state.get("freshness"))
        missing = set(_strings(state.get("missing_layers")))
        degraded = set(_strings(state.get("degraded_layers")))
        hard = set(_strings(state.get("hard_block_layers")))
        published: list[dict[str, Any]] = []
        for layer in PROFESSIONAL_STATE_LAYERS:
            layer_version = versions.get(layer)
            if not layer_version:
                continue
            readiness = "READY"
            if layer in hard:
                readiness = "HARD_BLOCK"
            elif layer in missing:
                readiness = "MISSING"
            elif layer in degraded:
                readiness = "DEGRADED"
            payload = _layer_payload(layer, state)
            row = self.publish_layer(
                symbol=symbol,
                layer=layer,
                version=layer_version,
                payload=payload,
                ttl_ms=ttl_ms,
                source=source,
                readiness_state=readiness,
                freshness_age_ms=_freshness_for_layer(layer, freshness),
                reason_codes=_layer_reason_codes(layer, state),
            )
            published.append(row.to_manifest_row())
        return {
            "schema_version": "versioned_state_layer_publish.v1",
            "symbol": self._key(symbol),
            "published_layer_count": len(published),
            "published_layers": published,
            "hot_path_read_contract": "SNAPSHOT_READ_FROM_VERSIONED_STATE_LAYERS",
        }

    def read_layer(self, symbol: str, layer: str) -> VersionedLayerRecord | None:
        key = (self._key(symbol), self._layer(layer))
        now = time.monotonic()
        with self._lock:
            self._read_count += 1
            rows = self._records.get(key) or []
            while rows and not rows[-1].is_fresh(now):
                rows.pop()
                self._expired_count += 1
            if not rows:
                self._read_miss_count += 1
                return None
            self._read_hit_count += 1
            return rows[-1]

    def build_snapshot_manifest(
        self,
        symbol: str,
        *,
        required_layers: Sequence[str] = PROFESSIONAL_STATE_LAYERS,
        expected_versions: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        started = time.perf_counter()
        now = time.monotonic()
        expected = {str(k): str(v) for k, v in dict(expected_versions or {}).items() if v not in (None, "")}
        layer_rows: dict[str, dict[str, Any]] = {}
        missing: list[str] = []
        stale: list[str] = []
        version_mismatch: list[str] = []
        for layer in tuple(str(x) for x in required_layers):
            record = self.read_layer(symbol, layer)
            if record is None:
                missing.append(layer)
                continue
            row = record.to_manifest_row(now)
            layer_rows[layer] = row
            if not row.get("fresh"):
                stale.append(layer)
            expected_version = expected.get(layer)
            if expected_version and str(row.get("version")) != expected_version:
                version_mismatch.append(layer)
        status = "PASS"
        if missing:
            status = "MISSING_LAYERS"
        if stale:
            status = "STALE_LAYERS"
        if version_mismatch:
            status = "VERSION_MISMATCH"
        return {
            "schema_version": "versioned_state_layer_manifest.v1",
            "symbol": self._key(symbol),
            "required_layers": list(required_layers),
            "layers": layer_rows,
            "missing_layers": missing,
            "stale_layers": stale,
            "version_mismatch_layers": version_mismatch,
            "snapshot_consistency_status": status,
            "read_latency_ms": round((time.perf_counter() - started) * 1000.0, 3),
            "hot_path_read_contract": "SNAPSHOT_READ_FROM_VERSIONED_STATE_LAYERS",
        }

    def metrics(self) -> dict[str, Any]:
        with self._lock:
            return {
                "versioned_layer_records": sum(len(rows) for rows in self._records.values()),
                "versioned_layer_publish_count": self._publish_count,
                "versioned_layer_read_count": self._read_count,
                "versioned_layer_read_hit_count": self._read_hit_count,
                "versioned_layer_read_miss_count": self._read_miss_count,
                "versioned_layer_expired_count": self._expired_count,
                "versioned_layer_keys": [f"{symbol}:{layer}" for symbol, layer in sorted(self._records.keys())],
                "hot_path_read_contract": "SNAPSHOT_READ_FROM_VERSIONED_STATE_LAYERS",
            }

    def _evict_key(self, key: tuple[str, str]) -> None:
        rows = self._records.get(key) or []
        if len(rows) > self.max_records_per_layer:
            self._records[key] = rows[-self.max_records_per_layer :]

    def _key(self, symbol: str) -> str:
        return str(symbol or "UNKNOWN").upper().strip()

    def _layer(self, layer: str) -> str:
        return str(layer or "unknown").lower().strip()


def _layer_payload(layer: str, state: Mapping[str, Any]) -> dict[str, Any]:
    mapping = {
        "instrument_universe": ("instrument_universe_readiness", "instrument_universe_snapshot"),
        "quote": ("selected_leg_executable_status", "data_source_summary"),
        "option_chain": ("_prepared_option_chain_snapshot", "data_source_summary"),
        "candles": ("mtf_readiness",),
        "features": ("policy_config_model_versions",),
        "risk": ("risk_readiness",),
        "position": ("position_readiness",),
        "broker_truth": ("broker_truth_readiness",),
    }
    out: dict[str, Any] = {}
    for key in mapping.get(layer, ()):
        value = state.get(key)
        if key == "_prepared_option_chain_snapshot" and value is not None:
            out["prepared_option_chain_snapshot_present"] = True
            out["prepared_option_chain_snapshot_type"] = value.__class__.__name__
        elif isinstance(value, Mapping):
            out[key] = dict(value)
        elif value is not None:
            out[key] = value
    return out


def _freshness_for_layer(layer: str, freshness: Mapping[str, Any]) -> float:
    aliases = {
        "quote": ("quote_age_ms", "underlying_quote_age_ms"),
        "option_chain": ("option_chain_age_ms",),
        "candles": ("candle_5m_age_ms", "mtf_5m_age_ms"),
        "position": ("position_age_ms",),
        "broker_truth": ("broker_truth_age_ms",),
    }
    for key in aliases.get(layer, ()):
        try:
            value = freshness.get(key)
            if value not in (None, "", "None", "null"):
                return float(value)
        except Exception:
            continue
    return 0.0


def _layer_reason_codes(layer: str, state: Mapping[str, Any]) -> tuple[str, ...]:
    reasons = _strings(state.get("reason_codes") or state.get("reasons"))
    layer_text = layer.upper()
    selected = [reason for reason in reasons if layer_text in str(reason).upper()]
    if layer == "quote":
        selected.extend(reason for reason in reasons if "SELECTED_LEG" in str(reason).upper() or "QUOTE" in str(reason).upper())
    if layer == "candles":
        selected.extend(reason for reason in reasons if "MTF" in str(reason).upper() or "CANDLE" in str(reason).upper())
    return tuple(dict.fromkeys(selected))


def _mapping(value: Any) -> dict[str, Any]:
    if isinstance(value, Mapping):
        return {str(k): v for k, v in value.items()}
    return {}


def _strings(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [x.strip() for x in value.replace("|", ",").split(",") if x.strip()]
    if isinstance(value, (list, tuple, set)):
        return [str(x) for x in value if str(x)]
    return [str(value)]
