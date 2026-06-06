from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from types import MappingProxyType
from typing import Any, Iterable, Mapping, Sequence
import copy
import threading
import time
import zlib

from optionedge_ai.data.mtf_candle_builder import MTFCandleBuilder
from optionedge_ai.state_store.live_data_contracts import QuoteState, QuoteStateStore


PHASE4_REQUIRED_TIMEFRAMES: tuple[str, ...] = ("1m", "3m", "5m", "15m", "30m")


@dataclass(frozen=True)
class CandleStateSnapshot:
    symbol: str
    snapshot_version: str
    created_at: str
    created_monotonic: float
    candles_1m: tuple[Mapping[str, Any], ...] = field(default_factory=tuple)
    latest_candle_time: Any = ""
    builder_lag_ms: float = 999999.0
    readiness_state: str = "UNKNOWN"
    reason_codes: tuple[str, ...] = field(default_factory=tuple)
    source_versions: Mapping[str, str] = field(default_factory=dict)
    scan_time_historical_calls: int = 0
    schema_version: str = "candle_state_snapshot.v1"

    def __post_init__(self) -> None:
        object.__setattr__(self, "candles_1m", tuple(MappingProxyType(copy.deepcopy(dict(row or {}))) for row in (self.candles_1m or ())))
        object.__setattr__(self, "source_versions", MappingProxyType(dict(self.source_versions or {})))
        object.__setattr__(self, "reason_codes", tuple(str(x) for x in (self.reason_codes or ()) if str(x)))

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "snapshot_version": self.snapshot_version,
            "created_at": self.created_at,
            "created_monotonic": self.created_monotonic,
            "candles_1m": [dict(row) for row in self.candles_1m],
            "latest_candle_time": self.latest_candle_time,
            "builder_lag_ms": self.builder_lag_ms,
            "readiness_state": self.readiness_state,
            "reason_codes": list(self.reason_codes),
            "source_versions": dict(self.source_versions),
            "scan_time_historical_calls": self.scan_time_historical_calls,
            "schema_version": self.schema_version,
        }


@dataclass(frozen=True)
class MTFStateSnapshot:
    symbol: str
    snapshot_version: str
    created_at: str
    created_monotonic: float
    mtf: Mapping[str, tuple[Mapping[str, Any], ...]] = field(default_factory=dict)
    readiness_state: str = "UNKNOWN"
    missing_timeframes: tuple[str, ...] = field(default_factory=tuple)
    degraded_timeframes: tuple[str, ...] = field(default_factory=tuple)
    reason_codes: tuple[str, ...] = field(default_factory=tuple)
    latest_candle_time_by_tf: Mapping[str, Any] = field(default_factory=dict)
    candle_age_ms_by_tf: Mapping[str, float] = field(default_factory=dict)
    builder_lag_ms_by_tf: Mapping[str, float] = field(default_factory=dict)
    source_versions: Mapping[str, str] = field(default_factory=dict)
    build_latency_ms: float = 0.0
    scan_time_historical_calls: int = 0
    schema_version: str = "mtf_state_snapshot.v2"

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "mtf",
            MappingProxyType({
                str(tf): tuple(MappingProxyType(copy.deepcopy(dict(row or {}))) for row in rows)
                for tf, rows in dict(self.mtf or {}).items()
            }),
        )
        for attr in ("latest_candle_time_by_tf", "candle_age_ms_by_tf", "builder_lag_ms_by_tf", "source_versions"):
            object.__setattr__(self, attr, MappingProxyType(dict(getattr(self, attr) or {})))
        for name in ("missing_timeframes", "degraded_timeframes", "reason_codes"):
            object.__setattr__(self, name, tuple(str(x) for x in getattr(self, name) or () if str(x)))

    @property
    def latest_candle_age_ms(self) -> float:
        values = [float(v) for v in self.candle_age_ms_by_tf.values() if v not in (None, "")]
        return min(values) if values else 999999.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "snapshot_version": self.snapshot_version,
            "created_at": self.created_at,
            "created_monotonic": self.created_monotonic,
            "mtf": {tf: [dict(row) for row in rows] for tf, rows in self.mtf.items()},
            "readiness_state": self.readiness_state,
            "missing_timeframes": list(self.missing_timeframes),
            "degraded_timeframes": list(self.degraded_timeframes),
            "reason_codes": list(self.reason_codes),
            "latest_candle_time_by_tf": dict(self.latest_candle_time_by_tf),
            "candle_age_ms_by_tf": dict(self.candle_age_ms_by_tf),
            "builder_lag_ms_by_tf": dict(self.builder_lag_ms_by_tf),
            "latest_candle_age_ms": self.latest_candle_age_ms,
            "source_versions": dict(self.source_versions),
            "build_latency_ms": self.build_latency_ms,
            "scan_time_historical_calls": self.scan_time_historical_calls,
            "schema_version": self.schema_version,
        }


@dataclass(frozen=True)
class FeatureStateSnapshot:
    symbol: str
    snapshot_version: str
    created_at: str
    created_monotonic: float
    features: Mapping[str, Any] = field(default_factory=dict)
    readiness_state: str = "UNKNOWN"
    reason_codes: tuple[str, ...] = field(default_factory=tuple)
    source_versions: Mapping[str, str] = field(default_factory=dict)
    compute_latency_ms: float = 0.0
    scan_time_historical_calls: int = 0
    schema_version: str = "feature_state_snapshot.v2"

    def __post_init__(self) -> None:
        object.__setattr__(self, "features", MappingProxyType(copy.deepcopy(dict(self.features or {}))))
        object.__setattr__(self, "source_versions", MappingProxyType(dict(self.source_versions or {})))
        object.__setattr__(self, "reason_codes", tuple(str(x) for x in self.reason_codes if str(x)))

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "snapshot_version": self.snapshot_version,
            "created_at": self.created_at,
            "created_monotonic": self.created_monotonic,
            "features": dict(self.features),
            "readiness_state": self.readiness_state,
            "reason_codes": list(self.reason_codes),
            "source_versions": dict(self.source_versions),
            "compute_latency_ms": self.compute_latency_ms,
            "scan_time_historical_calls": self.scan_time_historical_calls,
            "schema_version": self.schema_version,
        }


class CandleStateBuilder:
    """Incremental candle/MTF builder from approved in-memory market events.

    Phase-4 contract: this class never calls broker candle history APIs, never opens a
    network socket, and never rebuilds candles inside the decision hot path. It
    accepts WebSocket-first QuoteState events or pre-approved 1m candle rows and
    maintains immutable candle snapshots that MTFStateStore can publish.
    """

    def __init__(self, *, builder: MTFCandleBuilder | None = None, max_1m_candles: int = 600, builder_lag_limit_ms: float = 90000.0) -> None:
        self.builder = builder or MTFCandleBuilder()
        self.max_1m_candles = max(30, int(max_1m_candles or 600))
        self.builder_lag_limit_ms = max(1000.0, float(builder_lag_limit_ms or 90000.0))
        self._lock = threading.RLock()
        self._candles_by_symbol: dict[str, list[dict[str, Any]]] = {}
        self._open_candle_by_symbol: dict[str, dict[str, Any]] = {}
        self._latest_snapshot_by_symbol: dict[str, CandleStateSnapshot] = {}
        self._ingest_count = 0
        self._last_ingest_source = "NONE"

    def on_quote_state_update(self, quote: QuoteState) -> CandleStateSnapshot | None:
        """Update the forming 1m candle and publish only closed-bar state.

        Phase-4 strict rule: MTF and feature stores must be built from closed bars.
        The current forming minute is tracked separately and is not exposed to
        MTFStateStore until the next minute begins. This avoids treating an
        in-progress bar as a completed 1m/3m/5m/15m/30m candle.
        """
        identity = getattr(quote, "identity", None)
        symbol = _key(getattr(identity, "instrument", "") or getattr(identity, "underlying", "") or getattr(identity, "tradingsymbol", ""))
        tradingsymbol = _key(getattr(identity, "tradingsymbol", ""))
        if symbol not in {"NIFTY", "BANKNIFTY"} and tradingsymbol in {"NIFTY", "BANKNIFTY"}:
            symbol = tradingsymbol
        if symbol not in {"NIFTY", "BANKNIFTY"}:
            return None
        price = _float(getattr(quote, "ltp", None))
        if price is None or price <= 0:
            return None
        timestamp = _parse_time(getattr(quote, "exchange_timestamp", "") or getattr(quote, "receive_timestamp", ""))
        if timestamp is None:
            timestamp = datetime.now(timezone.utc)
        minute = timestamp.replace(second=0, microsecond=0)
        volume = _float(getattr(quote, "volume", None)) or 0.0
        source_version = str(getattr(quote, "raw_version", "") or getattr(quote, "monotonic_timestamp", "") or "QUOTE_STATE")
        with self._lock:
            rows = self._candles_by_symbol.setdefault(symbol, [])
            open_row = self._open_candle_by_symbol.get(symbol)
            if open_row and str(open_row.get("date")) == minute.isoformat():
                row = dict(open_row)
                row["high"] = max(float(row.get("high") or price), price)
                row["low"] = min(float(row.get("low") or price), price)
                row["close"] = price
                row["volume"] = max(float(row.get("volume") or 0.0), volume)
                row["source_version"] = source_version
                self._open_candle_by_symbol[symbol] = row
            else:
                if open_row:
                    closed = dict(open_row)
                    closed["closed"] = True
                    rows.append(closed)
                    if len(rows) > self.max_1m_candles:
                        del rows[:-self.max_1m_candles]
                self._open_candle_by_symbol[symbol] = {
                    "date": minute.isoformat(),
                    "timestamp": minute.isoformat(),
                    "open": price,
                    "high": price,
                    "low": price,
                    "close": price,
                    "volume": volume,
                    "source": "QuoteStateStore.WEBSOCKET",
                    "source_version": source_version,
                    "closed": False,
                }
            self._ingest_count += 1
            self._last_ingest_source = "QuoteStateStore.WEBSOCKET_CLOSED_BAR_BUILDER"
            snapshot = self._snapshot_from_rows_locked(symbol, rows, source_version=source_version)
            self._latest_snapshot_by_symbol[symbol] = snapshot
            return snapshot

    def publish_approved_1m_candles(self, *, symbol: str, candles_1m: Iterable[Mapping[str, Any]], source_version: str = "APPROVED_1M_CANDLE_SOURCE") -> CandleStateSnapshot:
        symbol_key = _key(symbol)
        rows = [dict(row or {}) for row in (candles_1m or [])]
        normalized = [self._normalize_candle_row(row) for row in rows if self._normalize_candle_row(row)]
        normalized = [dict(row, closed=True) for row in normalized]
        with self._lock:
            self._candles_by_symbol[symbol_key] = normalized[-self.max_1m_candles :]
            self._open_candle_by_symbol.pop(symbol_key, None)
            snapshot = self._snapshot_from_rows_locked(symbol_key, self._candles_by_symbol[symbol_key], source_version=source_version)
            self._latest_snapshot_by_symbol[symbol_key] = snapshot
            self._last_ingest_source = str(source_version or "APPROVED_1M_CANDLE_SOURCE")
            return snapshot

    def read(self, symbol: str) -> CandleStateSnapshot | None:
        with self._lock:
            return self._latest_snapshot_by_symbol.get(_key(symbol))

    def candles(self, symbol: str) -> tuple[Mapping[str, Any], ...]:
        snapshot = self.read(symbol)
        return tuple(snapshot.candles_1m) if snapshot else tuple()

    def build_mtf_snapshot(
        self,
        *,
        symbol: str,
        candles_1m: Iterable[Mapping[str, Any]] | None = None,
        timeframes: Sequence[str] = PHASE4_REQUIRED_TIMEFRAMES,
        min_candles_by_tf: Mapping[str, int] | None = None,
        max_candles: int | None = None,
        source_version: str = "",
    ) -> MTFStateSnapshot:
        started = time.perf_counter()
        symbol_key = _key(symbol)
        requested = tuple(str(tf) for tf in (timeframes or ()))
        rows_source = [dict(row or {}) for row in (candles_1m if candles_1m is not None else self.candles(symbol_key))]
        reasons: list[str] = []
        missing: list[str] = []
        degraded: list[str] = []
        try:
            mtf_raw = self.builder.build_from_1m(rows_source, timeframes=requested, max_candles=max_candles)
            mtf_raw = self._drop_incomplete_higher_timeframe_buckets(mtf_raw)
        except Exception as exc:
            return MTFStateSnapshot(
                symbol=symbol_key,
                snapshot_version=_version(symbol_key, "MTF", source_version, 0),
                created_at=datetime.now().isoformat(timespec="milliseconds"),
                created_monotonic=time.monotonic(),
                readiness_state="HARD_BLOCK",
                missing_timeframes=requested,
                reason_codes=(f"MTF_BUILD_ERROR:{exc.__class__.__name__}",),
                build_latency_ms=round((time.perf_counter() - started) * 1000.0, 3),
                scan_time_historical_calls=0,
            )
        mins = {str(k): int(v) for k, v in dict(min_candles_by_tf or {}).items()}
        for tf in requested:
            rows = list(mtf_raw.get(tf) or [])
            if not rows:
                missing.append(tf)
                reasons.append(_mtf_missing_reason(tf))
                if str(tf) == "5m":
                    reasons.append("MTF_TIMEFRAME_MISSING:5m")
                continue
            min_required = max(1, int(mins.get(tf, 1)))
            if len(rows) < min_required:
                degraded.append(tf)
                reasons.append(f"MTF_TIMEFRAME_INSUFFICIENT_CANDLES:{tf}:{len(rows)}/{min_required}")
                reasons.append(f"MTF_REQUIRED_TIMEFRAME_STALE:{tf}:{len(rows)}/{min_required}")
        readiness = "READY"
        if missing:
            # 5m is the common strategy-critical timeframe; any missing required
            # timeframe is a fail-fast exact reason, not NO_TRADE masking.
            readiness = "HARD_BLOCK"
        elif degraded:
            readiness = "DEGRADED"
        latest = {tf: _last_time(rows) for tf, rows in mtf_raw.items() if rows}
        ages = {tf: _age_ms_from_time(latest.get(tf)) for tf in latest}
        lag = {tf: ages.get(tf, 999999.0) for tf in requested}
        return MTFStateSnapshot(
            symbol=symbol_key,
            snapshot_version=_version(symbol_key, "MTF", source_version or self._snapshot_source_version(symbol_key), sum(len(v or []) for v in mtf_raw.values())),
            created_at=datetime.now().isoformat(timespec="milliseconds"),
            created_monotonic=time.monotonic(),
            mtf={tf: tuple(dict(row) for row in rows) for tf, rows in mtf_raw.items()},
            readiness_state=readiness,
            missing_timeframes=tuple(dict.fromkeys(missing)),
            degraded_timeframes=tuple(dict.fromkeys(degraded)),
            reason_codes=tuple(dict.fromkeys(reasons or [readiness])),
            latest_candle_time_by_tf=latest,
            candle_age_ms_by_tf=ages,
            builder_lag_ms_by_tf=lag,
            source_versions={"candle_1m": source_version or self._snapshot_source_version(symbol_key)},
            build_latency_ms=round((time.perf_counter() - started) * 1000.0, 3),
            scan_time_historical_calls=0,
        )

    def _drop_incomplete_higher_timeframe_buckets(self, mtf_raw: Mapping[str, list[Mapping[str, Any]]]) -> dict[str, list[dict[str, Any]]]:
        """Return only closed/complete higher-timeframe candles.

        MTFCandleBuilder can resample a partial 5m/15m/30m bucket if only a few
        1m bars are available. For live trading this is not a closed higher-TF
        candle. Filtering here ensures readiness reflects truly completed bars.
        """
        out: dict[str, list[dict[str, Any]]] = {}
        for tf, rows in dict(mtf_raw or {}).items():
            minutes = _timeframe_minutes(tf)
            cleaned: list[dict[str, Any]] = []
            for row in list(rows or []):
                item = dict(row or {})
                if minutes > 1 and int(item.get("source_count") or 0) < minutes:
                    continue
                item["closed"] = True
                cleaned.append(item)
            out[str(tf)] = cleaned
        return out

    def metrics(self) -> dict[str, Any]:
        with self._lock:
            return {
                "schema_version": "candle_state_builder_metrics.v1",
                "candle_ingest_count": self._ingest_count,
                "symbols": sorted(self._candles_by_symbol),
                "open_candle_symbols": sorted(self._open_candle_by_symbol),
                "last_ingest_source": self._last_ingest_source,
                "scan_time_historical_calls": 0,
                "hot_path_read_contract": "MEMORY_ONLY_INCREMENTAL_CANDLE_STATE",
            }

    def _normalize_candle_row(self, row: Mapping[str, Any]) -> dict[str, Any] | None:
        close = _float(row.get("close"))
        if close is None:
            return None
        ts = row.get("date") or row.get("timestamp") or row.get("time") or datetime.now(timezone.utc).replace(second=0, microsecond=0).isoformat()
        return {
            "date": str(ts),
            "timestamp": str(ts),
            "open": _float(row.get("open")) if _float(row.get("open")) is not None else close,
            "high": _float(row.get("high")) if _float(row.get("high")) is not None else close,
            "low": _float(row.get("low")) if _float(row.get("low")) is not None else close,
            "close": close,
            "volume": _float(row.get("volume")) or 0.0,
            "source": row.get("source") or "APPROVED_1M_CANDLE_SOURCE",
            "source_version": row.get("source_version") or "APPROVED_1M_CANDLE_SOURCE",
            "closed": True,
        }

    def _snapshot_from_rows_locked(self, symbol: str, rows: list[dict[str, Any]], *, source_version: str) -> CandleStateSnapshot:
        latest = _last_time(rows)
        lag = _age_ms_from_time(latest)
        reasons: list[str] = []
        readiness = "READY"
        if not rows:
            readiness = "HARD_BLOCK"
            reasons.append("CANDLE_1M_NOT_READY")
        elif lag > self.builder_lag_limit_ms:
            readiness = "DEGRADED"
            reasons.append("CANDLE_BUILDER_LAG_EXCEEDED")
        return CandleStateSnapshot(
            symbol=symbol,
            snapshot_version=_version(symbol, "CANDLES_1M", source_version, len(rows)),
            created_at=datetime.now().isoformat(timespec="milliseconds"),
            created_monotonic=time.monotonic(),
            candles_1m=tuple(copy.deepcopy(rows)),
            latest_candle_time=latest,
            builder_lag_ms=lag,
            readiness_state=readiness,
            reason_codes=tuple(reasons or [readiness]),
            source_versions={"quote_state": source_version or "QuoteStateStore.WEBSOCKET"},
            scan_time_historical_calls=0,
        )

    def _snapshot_source_version(self, symbol: str) -> str:
        snapshot = self.read(symbol)
        return snapshot.snapshot_version if snapshot else "NO_CANDLE_STATE"


class MTFStateStore:
    def __init__(self, *, required_timeframes: Sequence[str] = PHASE4_REQUIRED_TIMEFRAMES, freshness_limit_ms: float = 90000.0) -> None:
        self.required_timeframes = tuple(str(x) for x in (required_timeframes or PHASE4_REQUIRED_TIMEFRAMES))
        self.freshness_limit_ms = max(1000.0, float(freshness_limit_ms or 90000.0))
        self._lock = threading.RLock()
        self._snapshots: dict[str, MTFStateSnapshot] = {}
        self._publish_count = 0
        self._read_count = 0
        self._read_hit_count = 0
        self._read_miss_count = 0
        self._last_read_elapsed_ms = 0.0
        self._repair_scheduler: Any | None = None
        self._last_repair_request: dict[str, Any] = {}
        self._bound_builder_id: int | None = None

    def attach_repair_scheduler(self, scheduler: Any | None) -> None:
        with self._lock:
            self._repair_scheduler = scheduler

    def bind_to_candle_builder(self, candle_builder: CandleStateBuilder) -> None:
        """Subscribe to builder output without adding a decision-time rebuild path."""
        # The current builder is called by QuoteStateStore subscriber directly in
        # AppOrchestrator/DecisionPipeline; this method exists as an explicit
        # lifecycle hook for tests and future feed adapters.
        with self._lock:
            self._bound_builder_id = id(candle_builder)

    def publish(self, snapshot: MTFStateSnapshot) -> MTFStateSnapshot:
        snapshot = self._apply_freshness_policy(snapshot)
        with self._lock:
            self._snapshots[_key(snapshot.symbol)] = snapshot
            self._publish_count += 1
        return snapshot

    def publish_from_candles(self, *, symbol: str, candle_builder: CandleStateBuilder, min_candles_by_tf: Mapping[str, int] | None = None, max_candles: int | None = None) -> MTFStateSnapshot:
        snapshot = candle_builder.build_mtf_snapshot(
            symbol=symbol,
            timeframes=self.required_timeframes,
            min_candles_by_tf=min_candles_by_tf,
            max_candles=max_candles,
        )
        return self.publish(snapshot)

    def _apply_freshness_policy(self, snapshot: MTFStateSnapshot) -> MTFStateSnapshot:
        """Hard-block required MTF snapshots whose latest closed bar is stale.

        Phase-4 requires required timeframes to be prebuilt and fresh. A
        snapshot with enough closed bars is still not trade-eligible if its
        latest closed candle is older than the configured freshness limit. This
        policy is applied at publish time so decision, dashboard, and reports all
        see the same truth state.
        """
        stale_tfs: list[str] = []
        extra_reasons: list[str] = []
        for tf in self.required_timeframes:
            age = float(snapshot.candle_age_ms_by_tf.get(tf, 999999.0) or 999999.0)
            # Higher-timeframe closed candles are expected to be older than a 1m
            # candle during the active interval.  Use timeframe-aware age so a
            # valid 5m/15m/30m closed candle is not falsely marked stale before
            # the next closed candle is due, while still hard-blocking truly old
            # or missing required MTF state.
            allowed_age = self._freshness_allowed_age_ms(tf)
            if age > allowed_age:
                stale_tfs.append(tf)
                extra_reasons.append(f"MTF_REQUIRED_TIMEFRAME_STALE:{tf}:{round(age, 3)}>{round(allowed_age, 3)}")
        if not stale_tfs:
            return snapshot
        readiness = "HARD_BLOCK"
        return MTFStateSnapshot(
            symbol=snapshot.symbol,
            snapshot_version=_version(snapshot.symbol, "MTF_STALE", snapshot.snapshot_version, len(stale_tfs)),
            created_at=snapshot.created_at,
            created_monotonic=snapshot.created_monotonic,
            mtf=snapshot.mtf,
            readiness_state=readiness,
            missing_timeframes=snapshot.missing_timeframes,
            degraded_timeframes=tuple(dict.fromkeys([*snapshot.degraded_timeframes, *stale_tfs])),
            reason_codes=tuple(dict.fromkeys([*snapshot.reason_codes, *extra_reasons])),
            latest_candle_time_by_tf=snapshot.latest_candle_time_by_tf,
            candle_age_ms_by_tf=snapshot.candle_age_ms_by_tf,
            builder_lag_ms_by_tf=snapshot.builder_lag_ms_by_tf,
            source_versions={**dict(snapshot.source_versions), "freshness_policy": f"{self.freshness_limit_ms}ms"},
            build_latency_ms=snapshot.build_latency_ms,
            scan_time_historical_calls=0,
        )

    def read(self, symbol: str) -> MTFStateSnapshot | None:
        started = time.perf_counter()
        with self._lock:
            self._read_count += 1
            snapshot = self._snapshots.get(_key(symbol))
            self._last_read_elapsed_ms = round((time.perf_counter() - started) * 1000.0, 3)
            if snapshot is None:
                self._read_miss_count += 1
                return None
            self._read_hit_count += 1
            return snapshot

    def prepared_state_fragment(self, symbol: str) -> dict[str, Any]:
        snapshot = self.read(symbol)
        read_ms = self.metrics().get("mtf_store_read_ms", 0.0)
        if snapshot is None:
            repair = self._queue_mtf_repair(symbol, ["MTF_5M_NOT_READY"], snapshot_version="")
            return {
                "state_versions": {"candles": "", "mtf": ""},
                "freshness_ages_ms": {"candle_5m_age_ms": 999999.0},
                "mtf_readiness": {
                    "status": "HARD_BLOCK",
                    "reason_codes": ["MTF_5M_NOT_READY"],
                    "source": "MTFStateStore.read",
                    "mtf_ready_by_tf": {tf: False for tf in self.required_timeframes},
                },
                "hard_block_layers": ["candles", "mtf"],
                "reason_codes": ["MTF_5M_NOT_READY", "DATA_NOT_READY_REPAIR_QUEUED:HISTORICAL_MTF_BACKFILL"],
                "runtime_proof_metrics": {
                    "scan_time_historical_calls": 0,
                    "mtf_store_read_ms": read_ms,
                    "historical_repair_queue_lag": repair.get("queue_lag_ms", 0.0),
                },
                "data_source_summary": {"mtf_truth_source": "MTFStateStore", "scan_time_historical_calls": 0, "historical_repair": repair},
            }
        reasons = list(snapshot.reason_codes)
        hard = []
        degraded = []
        if snapshot.readiness_state == "HARD_BLOCK":
            hard = ["candles", "mtf"]
        elif snapshot.readiness_state == "DEGRADED":
            degraded = ["mtf"]
        if snapshot.readiness_state != "READY":
            repair = self._queue_mtf_repair(symbol, reasons, snapshot_version=snapshot.snapshot_version)
        else:
            repair = {"repair_queued": False, "current_decision_waited_for_repair": False, "queue_lag_ms": 0.0}
        five_min_age = float(snapshot.candle_age_ms_by_tf.get("5m", snapshot.latest_candle_age_ms))
        return {
            "state_versions": {"candles": (snapshot.source_versions.get("candle_1m") if snapshot.source_versions.get("candle_1m") != "NO_CANDLE_STATE" else snapshot.snapshot_version), "mtf": snapshot.snapshot_version},
            "freshness_ages_ms": {"candle_5m_age_ms": five_min_age},
            "mtf_readiness": {
                "status": snapshot.readiness_state,
                "missing_timeframes": list(snapshot.missing_timeframes),
                "degraded_timeframes": list(snapshot.degraded_timeframes),
                "reason_codes": reasons,
                "mtf_ready_by_tf": self._ready_by_timeframe(snapshot),
                "candle_builder_lag_ms_by_tf": dict(snapshot.builder_lag_ms_by_tf),
                "source": "MTFStateStore.read",
            },
            "degraded_layers": degraded,
            "hard_block_layers": hard,
            "reason_codes": list(dict.fromkeys([*reasons, *( ["DATA_NOT_READY_REPAIR_QUEUED:HISTORICAL_MTF_BACKFILL"] if repair.get("repair_queued") else [] )])),
            "runtime_proof_metrics": {
                "scan_time_historical_calls": 0,
                "mtf_store_read_ms": read_ms,
                "candle_builder_lag_ms_by_tf": dict(snapshot.builder_lag_ms_by_tf),
                "mtf_ready_by_tf": self._ready_by_timeframe(snapshot),
                "historical_repair_queue_lag": repair.get("queue_lag_ms", 0.0),
            },
            "data_source_summary": {"mtf_truth_source": "MTFStateStore", "scan_time_historical_calls": 0, "historical_repair": repair},
        }

    def dashboard_truth_rows(self, symbol: str | None = None) -> list[dict[str, Any]]:
        wanted = _key(symbol) if symbol else ""
        with self._lock:
            items = list(self._snapshots.items())
        rows: list[dict[str, Any]] = []
        for sym, snapshot in items:
            if wanted and sym != wanted:
                continue
            rows.append({
                "timestamp": snapshot.created_at,
                "instrument": snapshot.symbol,
                "truth_layer": "MTF_DATA_TRUTH",
                "status": snapshot.readiness_state,
                "reason": ",".join(snapshot.reason_codes),
                "mtf_ready_by_tf": self._ready_by_timeframe(snapshot),
                "candle_builder_lag_ms_by_tf": dict(snapshot.builder_lag_ms_by_tf),
                "scan_time_historical_calls": 0,
                "snapshot_version": snapshot.snapshot_version,
                "source": "MTFStateStore.dashboard_truth_rows",
            })
        return rows

    def _freshness_allowed_age_ms(self, tf: Any) -> float:
        minutes = max(1, _timeframe_minutes(tf))
        return max(self.freshness_limit_ms, (minutes * 60_000.0) + self.freshness_limit_ms)

    def _ready_by_timeframe(self, snapshot: MTFStateSnapshot) -> dict[str, bool]:
        """Return true only for present, fresh, non-degraded required timeframes.

        Phase-4 metric contract: mtf_ready_by_tf must not report stale or
        degraded required timeframes as ready. Missing, stale, and degraded
        timeframes are all not trade-ready for strategy contracts requiring MTF.
        """
        missing = {str(x) for x in snapshot.missing_timeframes}
        degraded = {str(x) for x in snapshot.degraded_timeframes}
        out: dict[str, bool] = {}
        for tf in self.required_timeframes:
            tf_key = str(tf)
            rows = list((snapshot.mtf or {}).get(tf_key) or [])
            age = float(snapshot.candle_age_ms_by_tf.get(tf_key, 999999.0) or 999999.0)
            out[tf_key] = bool(rows) and tf_key not in missing and tf_key not in degraded and age <= self._freshness_allowed_age_ms(tf_key)
        return out

    def _drop_incomplete_higher_timeframe_buckets(self, mtf_raw: Mapping[str, list[Mapping[str, Any]]]) -> dict[str, list[dict[str, Any]]]:
        """Return only closed/complete higher-timeframe candles.

        MTFCandleBuilder can resample a partial 5m/15m/30m bucket if only a few
        1m bars are available. For live trading this is not a closed higher-TF
        candle. Filtering here ensures readiness reflects truly completed bars.
        """
        out: dict[str, list[dict[str, Any]]] = {}
        for tf, rows in dict(mtf_raw or {}).items():
            minutes = _timeframe_minutes(tf)
            cleaned: list[dict[str, Any]] = []
            for row in list(rows or []):
                item = dict(row or {})
                if minutes > 1 and int(item.get("source_count") or 0) < minutes:
                    continue
                item["closed"] = True
                cleaned.append(item)
            out[str(tf)] = cleaned
        return out

    def metrics(self) -> dict[str, Any]:
        with self._lock:
            return {
                "schema_version": "mtf_state_store_metrics.v2",
                "mtf_publish_count": self._publish_count,
                "mtf_read_count": self._read_count,
                "mtf_read_hit_count": self._read_hit_count,
                "mtf_read_miss_count": self._read_miss_count,
                "mtf_store_read_ms": self._last_read_elapsed_ms,
                "symbols": sorted(self._snapshots),
                "required_timeframes": list(self.required_timeframes),
                "scan_time_historical_calls": 0,
                "historical_repair_queue_lag": self._last_repair_request.get("queue_lag_ms", 0.0),
                "last_historical_repair_request": dict(self._last_repair_request),
                "hot_path_read_contract": "MEMORY_ONLY_MTF_STATE_READ",
            }

    def _queue_mtf_repair(self, symbol: str, reasons: Sequence[str], *, snapshot_version: str) -> dict[str, Any]:
        out = {"repair_queued": False, "current_decision_waited_for_repair": False, "repair_kind": "HISTORICAL_MTF_BACKFILL", "priority": "P3_HISTORICAL_MTF_BACKFILL", "queue_lag_ms": 0.0}
        scheduler = self._repair_scheduler
        if scheduler is None or not hasattr(scheduler, "submit_repair"):
            out["reason"] = "API_REPAIR_SCHEDULER_NOT_ATTACHED"
        else:
            try:
                result = scheduler.submit_repair(
                    repair_kind="HISTORICAL_MTF_BACKFILL",
                    dedupe_key=f"HISTORICAL_MTF_BACKFILL:{_key(symbol)}:{snapshot_version or 'MISSING'}",
                    payload={"symbol": _key(symbol), "reason_codes": list(dict.fromkeys(reasons)), "current_decision_waits_for_repair": False},
                    max_retries=1,
                )
                payload = result.to_dict() if hasattr(result, "to_dict") else dict(result or {})
                out.update(payload)
                out["repair_queued"] = bool(payload.get("accepted"))
                out["current_decision_waited_for_repair"] = False
                out["queue_lag_ms"] = float(payload.get("queue_lag_ms", 0.0) or 0.0)
            except Exception as exc:
                out["reason"] = f"HISTORICAL_MTF_REPAIR_SUBMIT_FAILED:{exc!r}"
        with self._lock:
            self._last_repair_request = dict(out)
        return out


class FeatureStateStore:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._snapshots: dict[str, FeatureStateSnapshot] = {}
        self._publish_count = 0
        self._read_count = 0
        self._read_hit_count = 0
        self._read_miss_count = 0
        self._last_read_elapsed_ms = 0.0

    def publish_from_mtf(self, snapshot: MTFStateSnapshot) -> FeatureStateSnapshot:
        started = time.perf_counter()
        features: dict[str, Any] = {}
        reasons: list[str] = []
        for tf, rows in snapshot.mtf.items():
            rows_list = [dict(row) for row in rows]
            if not rows_list:
                continue
            closes = [_float(row.get("close")) for row in rows_list if _float(row.get("close")) is not None]
            highs = [_float(row.get("high")) for row in rows_list if _float(row.get("high")) is not None]
            lows = [_float(row.get("low")) for row in rows_list if _float(row.get("low")) is not None]
            volumes = [_float(row.get("volume")) or 0.0 for row in rows_list]
            if not closes:
                reasons.append(f"FEATURE_CLOSE_SERIES_MISSING:{tf}")
                continue
            first = float(closes[0])
            last = float(closes[-1])
            high = max(highs) if highs else last
            low = min(lows) if lows else last
            total_vol = sum(volumes)
            vwap_num = sum((_float(row.get("close")) or 0.0) * (_float(row.get("volume")) or 0.0) for row in rows_list)
            features[f"{tf}_candle_count"] = len(rows_list)
            features[f"{tf}_last_close"] = last
            features[f"{tf}_close_change"] = round(last - first, 4)
            features[f"{tf}_direction"] = "UP" if last > first else ("DOWN" if last < first else "FLAT")
            features[f"{tf}_last_range"] = _last_range(rows_list[-1])
            features[f"{tf}_atr_proxy"] = round(sum((_last_range(row) or 0.0) for row in rows_list) / max(1, len(rows_list)), 4)
            features[f"{tf}_vwap"] = round(vwap_num / total_vol, 4) if total_vol > 0 else last
            features[f"{tf}_opening_range_high"] = high
            features[f"{tf}_opening_range_low"] = low
            features[f"{tf}_liquidity_volume"] = round(total_vol, 4)
            features[f"{tf}_premium_decay_proxy"] = round(max(0.0, first - last), 4)
            features[f"{tf}_slippage_proxy"] = round((_last_range(rows_list[-1]) or 0.0) * 0.05, 4)
        # Phase-4 anti-fake-data contract: candle-derived feature state must not
        # invent OI/PCR values.  These fields require option-chain/OI inputs and
        # are therefore published as explicit unavailable markers until a real
        # upstream OI/PCR feature source is wired into FeatureStateStore.
        features.setdefault("oi_delta", "NOT_AVAILABLE_IN_CANDLE_STATE")
        features.setdefault("pcr", "NOT_AVAILABLE_IN_CANDLE_STATE")
        features.setdefault("oi_pcr_source", "UNAVAILABLE_REQUIRES_OPTION_CHAIN_OI_STATE")
        readiness = "READY" if features and snapshot.readiness_state != "HARD_BLOCK" else "HARD_BLOCK"
        if snapshot.readiness_state != "READY":
            reasons.extend(snapshot.reason_codes)
            if snapshot.readiness_state == "DEGRADED" and readiness == "READY":
                readiness = "DEGRADED"
        if not features:
            reasons.append("FEATURE_STATE_NOT_READY")
        feature_snapshot = FeatureStateSnapshot(
            symbol=snapshot.symbol,
            snapshot_version=_version(snapshot.symbol, "FEATURES", snapshot.snapshot_version, len(features)),
            created_at=datetime.now().isoformat(timespec="milliseconds"),
            created_monotonic=time.monotonic(),
            features=features,
            readiness_state=readiness,
            reason_codes=tuple(dict.fromkeys(reasons or [readiness])),
            source_versions={"mtf": snapshot.snapshot_version},
            compute_latency_ms=round((time.perf_counter() - started) * 1000.0, 3),
            scan_time_historical_calls=0,
        )
        with self._lock:
            self._snapshots[_key(snapshot.symbol)] = feature_snapshot
            self._publish_count += 1
        return feature_snapshot

    def read(self, symbol: str) -> FeatureStateSnapshot | None:
        started = time.perf_counter()
        with self._lock:
            self._read_count += 1
            snapshot = self._snapshots.get(_key(symbol))
            self._last_read_elapsed_ms = round((time.perf_counter() - started) * 1000.0, 3)
            if snapshot is None:
                self._read_miss_count += 1
                return None
            self._read_hit_count += 1
            return snapshot

    def prepared_state_fragment(self, symbol: str) -> dict[str, Any]:
        snapshot = self.read(symbol)
        read_ms = self.metrics().get("feature_store_read_ms", 0.0)
        if snapshot is None:
            return {
                "state_versions": {"features": ""},
                "policy_config_model_versions": {"feature_state": ""},
                "hard_block_layers": ["features"],
                "reason_codes": ["FEATURE_STATE_NOT_READY"],
                "feature_readiness": {"status": "HARD_BLOCK", "reason_codes": ["FEATURE_STATE_NOT_READY"], "source": "FeatureStateStore.read"},
                "runtime_proof_metrics": {"feature_store_read_ms": read_ms, "scan_time_historical_calls": 0},
            }
        return {
            "state_versions": {"features": snapshot.snapshot_version, "feature_version": snapshot.snapshot_version},
            "policy_config_model_versions": {"feature_state": snapshot.snapshot_version},
            "degraded_layers": ["features"] if snapshot.readiness_state == "DEGRADED" else [],
            "hard_block_layers": ["features"] if snapshot.readiness_state == "HARD_BLOCK" else [],
            "reason_codes": list(snapshot.reason_codes),
            "feature_readiness": {"status": snapshot.readiness_state, "reason_codes": list(snapshot.reason_codes), "source": "FeatureStateStore.read", "feature_store_read_ms": read_ms},
            "runtime_proof_metrics": {"feature_store_read_ms": read_ms, "scan_time_historical_calls": 0},
        }

    def dashboard_truth_rows(self, symbol: str | None = None) -> list[dict[str, Any]]:
        wanted = _key(symbol) if symbol else ""
        with self._lock:
            items = list(self._snapshots.items())
        rows: list[dict[str, Any]] = []
        for sym, snapshot in items:
            if wanted and sym != wanted:
                continue
            rows.append({
                "timestamp": snapshot.created_at,
                "instrument": snapshot.symbol,
                "truth_layer": "FEATURE_DATA_TRUTH",
                "status": snapshot.readiness_state,
                "reason": ",".join(snapshot.reason_codes),
                "feature_version": snapshot.snapshot_version,
                "scan_time_historical_calls": 0,
                "source": "FeatureStateStore.dashboard_truth_rows",
            })
        return rows

    def metrics(self) -> dict[str, Any]:
        with self._lock:
            return {
                "schema_version": "feature_state_store_metrics.v2",
                "feature_publish_count": self._publish_count,
                "feature_read_count": self._read_count,
                "feature_read_hit_count": self._read_hit_count,
                "feature_read_miss_count": self._read_miss_count,
                "feature_store_read_ms": self._last_read_elapsed_ms,
                "symbols": sorted(self._snapshots),
                "scan_time_historical_calls": 0,
                "hot_path_read_contract": "MEMORY_ONLY_FEATURE_STATE_READ",
            }


def _key(symbol: Any) -> str:
    text = str(symbol or "").strip().upper().replace(" ", "")
    return "BANKNIFTY" if text == "NIFTYBANK" else text


def _version(symbol: str, layer: str, source_version: str, count: int) -> str:
    checksum = zlib.crc32(str(source_version or "").encode("utf-8")) & 0xFFFFFFFF
    return f"{_key(symbol)}:{layer}:count={int(count)}:{checksum:x}"


def _last_time(rows: Iterable[Mapping[str, Any]]) -> Any:
    rows_list = list(rows or [])
    if not rows_list:
        return ""
    last = dict(rows_list[-1] or {})
    return last.get("date") or last.get("timestamp") or last.get("time") or ""


def _parse_time(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def _age_ms_from_time(value: Any) -> float:
    parsed = _parse_time(value)
    if parsed is None:
        return 999999.0
    return max(0.0, round((datetime.now(timezone.utc) - parsed.astimezone(timezone.utc)).total_seconds() * 1000.0, 3))


def _timeframe_minutes(tf: Any) -> int:
    text = str(tf or "").strip().lower().replace("minute", "m").replace("min", "m")
    if text in {"1h", "60m"}:
        return 60
    if text.endswith("m"):
        try:
            return int(text[:-1])
        except Exception:
            return 1
    try:
        return int(text)
    except Exception:
        return 1


def _mtf_missing_reason(tf: str) -> str:
    return "MTF_5M_NOT_READY" if str(tf) == "5m" else f"MTF_TIMEFRAME_MISSING:{tf}"


def _float(value: Any) -> float | None:
    try:
        if value in (None, "", "None", "null"):
            return None
        return float(value)
    except Exception:
        return None


def _last_range(row: Mapping[str, Any]) -> float | None:
    high = _float(row.get("high"))
    low = _float(row.get("low"))
    if high is None or low is None:
        return None
    return round(high - low, 4)
