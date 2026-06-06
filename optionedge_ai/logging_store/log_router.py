from __future__ import annotations
from datetime import datetime
from typing import Any, Dict, List, Tuple
from uuid import uuid4
import atexit
import queue
import threading
import time

from optionedge_ai.contracts.models import to_flat_dict, SCHEMA_VERSION
from optionedge_ai.contracts.enums import StorageType
from .csv_store import CsvStore
from .db_store import DbStore
from optionedge_ai.unified_truth import UnifiedTruthPublishClassifier, UnifiedTimeAuthority, UnifiedSchemaContractRegistry, UnifiedIdentityCorrelationAuthority, UnifiedFreshnessLatencyAuthority, UnifiedIdempotencyDedupAuthority, UnifiedTransactionAtomicityAuthority, UnifiedRecoveryRestartAuthority, UnifiedModelFeatureTruthAuthority, UnifiedConfigSnapshotAuthority, UnifiedManualOverrideTruthAuthority


class LogRouter:
    """Schema-enforcing log router.

    Every log row gets strict identifiers even when the source object does not
    provide them. This keeps CSV output usable later for replay, ML features and
    self-learning datasets.
    """

    REQUIRED_FIELDS = ("schema_version", "decision_id", "trade_id", "snapshot_id")

    def __init__(self, storage_type: str, csv_path: str, db_url: str | None = None, settings: Any = None):
        self.settings = settings
        self.market_fast_mode = bool(self._get_setting("unified_truth.market_fast_mode", False))
        self.mirror_write_mode = str(self._get_setting("unified_truth.mirror_write_mode", "sync")).lower()
        self.mirror_enabled = bool(self._get_setting("unified_truth.mirror_enabled", True))
        self.mirror_queue_maxsize = int(self._get_setting("unified_truth.mirror_queue_maxsize", 20000) or 20000)
        self.mirror_flush_batch_size = int(self._get_setting("unified_truth.mirror_flush_batch_size", 250) or 250)
        self.mirror_flush_interval_seconds = float(self._get_setting("unified_truth.mirror_flush_interval_seconds", 2) or 2)
        self._append_lock = threading.RLock()
        # v11.28.82: market-scan hot-path log events must not be written by
        # parallel symbol threads.  A single writer queue removes CSV/SQLite lock
        # contention and keeps decision/risk/truth persistence ordered without
        # letting normal NO_TRADE/watch/analysis rows block market scanning.
        self.hot_path_async_enabled = bool(self._get_setting("logging.hot_path_async.enabled", False))
        self.hot_path_async_categories = {str(x).strip().lower() for x in (self._get_setting("logging.hot_path_async.categories", []) or [])}
        if not self.hot_path_async_categories:
            self.hot_path_async_categories = {
                "decisions", "decision_summary", "chart_intelligence", "volatility_intelligence",
                "volatility_surface", "volatility_skew", "volatility_term_structure", "candles",
                "market_prediction", "prediction_risk", "professional_context", "risk",
                "portfolio_risk", "portfolio_exposure", "portfolio_stress", "decision_intelligence",
                "ai_shadow", "ai_feature_store", "strike_selection", "risk_reward", "quant_scenario",
                "scenario_payoff", "trade_candidates", "data_feed_recovery", "daily_activity_summary",
            }
        self.hot_path_force_sync_categories = {str(x).strip().lower() for x in (self._get_setting("logging.hot_path_async.force_sync_categories", []) or [])}
        if not self.hot_path_force_sync_categories:
            self.hot_path_force_sync_categories = {
                "executions", "orders", "broker_reconciliation", "broker_reconciliation_hard_gate",
                "capital_events", "capital_consistency", "lot_size_validation", "data_truth",
                "data_truth_legs", "kill_switch", "manual_control", "live_readiness_checklist",
                "position_lifecycle", "partial_exit", "exit_orders", "alerts", "unified_data_truth",
                "instrument_master_freshness", "position_reconciliation_repair", "recovery",
            }
        self.hot_path_queue_maxsize = int(self._get_setting("logging.hot_path_async.queue_maxsize", 50000) or 50000)
        self.hot_path_flush_batch_size = int(self._get_setting("logging.hot_path_async.flush_batch_size", 500) or 500)
        self.hot_path_flush_interval_seconds = float(self._get_setting("logging.hot_path_async.flush_interval_seconds", 0.25) or 0.25)
        self.hot_path_log_warning_threshold_ms = float(self._get_setting("logging.hot_path_async.warning_threshold_ms", 25) or 25)
        self._hot_path_queue: queue.Queue[Tuple[str, Dict[str, Any]]] | None = None
        self._hot_path_worker: threading.Thread | None = None
        self._hot_path_stop = threading.Event()
        self._hot_path_dropped = 0
        self._hot_path_enqueued = 0
        self._hot_path_written = 0
        self._local = threading.local()
        self._mirror_queue: queue.Queue[Tuple[str, Dict[str, Any]]] | None = None
        self._mirror_worker: threading.Thread | None = None
        self._mirror_stop = threading.Event()
        self._mirror_dropped = 0
        if storage_type.upper() == StorageType.DB.value:
            self.store = DbStore(db_url or "sqlite:///data/optionedge_ai.db")
        else:
            self.store = CsvStore(csv_path)
        self.truth_publisher = UnifiedTruthPublishClassifier()
        self.time_authority = UnifiedTimeAuthority()
        self.schema_registry = UnifiedSchemaContractRegistry()
        self.identity_authority = UnifiedIdentityCorrelationAuthority()
        self.freshness_authority = UnifiedFreshnessLatencyAuthority(time_authority=self.time_authority)
        self.idempotency_authority = UnifiedIdempotencyDedupAuthority(settings=settings)
        self.transaction_authority = UnifiedTransactionAtomicityAuthority(settings=settings)
        self.recovery_authority = UnifiedRecoveryRestartAuthority()
        self.model_feature_authority = UnifiedModelFeatureTruthAuthority()
        self.config_snapshot_authority = UnifiedConfigSnapshotAuthority()
        self.manual_override_authority = UnifiedManualOverrideTruthAuthority()
        if self.hot_path_async_enabled:
            self._start_hot_path_worker()
            atexit.register(self.shutdown)
        if self.mirror_enabled and self.mirror_write_mode in {"background", "async", "queued"}:
            self._start_mirror_worker()
            atexit.register(self.shutdown)

    def log(self, category: str, obj: Any, *, force_sync: bool = False):
        """Log a record.

        Normal decision/dashboard/analytics categories can be queued to a single
        background writer so parallel symbol scan threads never compete on the
        same CSV/DB files. Critical execution/risk-control categories remain
        synchronous by policy.
        """
        record: Dict[str, Any] = to_flat_dict(obj) if hasattr(obj, '__dataclass_fields__') else dict(obj)
        if (
            self.hot_path_async_enabled
            and not force_sync
            and not bool(getattr(self._local, "in_hot_path_worker", False))
            and self._should_async_log(category, record)
        ):
            return self._enqueue_hot_path_log(category, record)
        return self._log_sync(category, record)

    def log_async(self, category: str, obj: Any):
        record: Dict[str, Any] = to_flat_dict(obj) if hasattr(obj, '__dataclass_fields__') else dict(obj)
        return self._enqueue_hot_path_log(category, record)

    def log_sync(self, category: str, obj: Any):
        record: Dict[str, Any] = to_flat_dict(obj) if hasattr(obj, '__dataclass_fields__') else dict(obj)
        return self._log_sync(category, record)

    def _should_async_log(self, category: str, record: Dict[str, Any]) -> bool:
        cat = str(category or "").lower()
        stage = str(record.get("stage") or record.get("truth_stage") or "").upper()
        if cat == "unified_data_truth" and stage in {"POST_DECISION", "POST_DECISION_DATA_UNSAFE_FAST_FAIL"}:
            return True
        if cat in self.hot_path_force_sync_categories:
            return False
        # Never queue records that can directly affect order routing, kill-switch,
        # broker truth, or protection verification.  Those stay synchronous even
        # if someone accidentally adds their category to async config.
        sev = str(record.get("severity") or record.get("rejection_severity") or "").upper()
        event = str(record.get("event_type") or record.get("category") or record.get("status") or "").upper()
        critical_words = ("ORDER", "EXECUT", "KILL_SWITCH", "BROKER_DESYNC", "PROTECTION", "POSITION_MISMATCH", "CAPITAL_CONSISTENCY")
        if sev in {"FATAL", "CRITICAL"} or any(w in event for w in critical_words):
            return False
        return cat in self.hot_path_async_categories

    def _enqueue_hot_path_log(self, category: str, record: Dict[str, Any]):
        if self._hot_path_queue is None:
            self._start_hot_path_worker()
        try:
            payload = dict(record)
            payload.setdefault("hot_path_write_mode", "SINGLE_WRITER_ASYNC_QUEUE")
            payload.setdefault("hot_path_enqueued_at", datetime.now().isoformat())
            self._hot_path_queue.put_nowait((str(category), payload))  # type: ignore[union-attr]
            self._hot_path_enqueued += 1
            return "QUEUED_ASYNC"
        except queue.Full:
            self._hot_path_dropped += 1
            # Do not block the market scan on normal analytics logs.  Return a
            # visible marker; diagnostics can inspect LogRouter.metrics().
            return "ASYNC_QUEUE_FULL_DROPPED"

    def _log_sync(self, category: str, record: Dict[str, Any]):
        started = time.perf_counter()
        normalized = self._normalize_record(category, record)
        # v11.28.57 Unified Schema / Contract Version Truth: normalize legacy
        # aliases and stamp strict schema-contract fields before time/publish.
        normalized, schema_result = self.schema_registry.canonicalize_record(category, normalized)
        # v11.28.56 Unified Time Truth: every shared log row gets one exchange-aware
        # timestamp contract before central publish mirroring. This makes candle, quote,
        # order, alert, dashboard and Excel timing auditable under the same clock.
        normalized = self.time_authority.stamp_record(category, normalized)
        # v11.28.59 Unified Freshness / Latency Truth: availability is not enough;
        # every reusable live data row gets quote/candle/chain/broker/capital/order age checks.
        normalized = self.freshness_authority.stamp_record(category, normalized)
        # v11.28.58 Unified Identity / Correlation Truth.
        normalized = self.identity_authority.stamp_record(category, normalized)
        normalized = self.idempotency_authority.stamp_record(category, normalized)
        normalized = self.transaction_authority.stamp_record(category, normalized)
        normalized = self.recovery_authority.stamp_record(category, normalized)
        normalized = self.model_feature_authority.stamp_record(category, normalized)
        normalized = self.config_snapshot_authority.stamp_record(category, normalized)
        normalized = self.manual_override_authority.stamp_record(category, normalized)
        normalized = self.truth_publisher.stamp_record(category, normalized)
        path = self._append_store(category, normalized)
        schema_mirrors = self.schema_registry.mirror_categories(category, normalized, schema_result)
        identity_mirrors = self.identity_authority.mirror_categories(category, normalized)
        freshness_mirrors = self.freshness_authority.mirror_categories(category, normalized)
        idempotency_mirrors = self.idempotency_authority.mirror_categories(category, normalized)
        transaction_mirrors = self.transaction_authority.mirror_categories(category, normalized)
        recovery_mirrors = self.recovery_authority.mirror_categories(category, normalized)
        model_feature_mirrors = self.model_feature_authority.mirror_categories(category, normalized)
        config_snapshot_mirrors = self.config_snapshot_authority.mirror_categories(category, normalized)
        manual_override_mirrors = self.manual_override_authority.mirror_categories(category, normalized)
        mirrors = list(self.truth_publisher.mirror_categories(category, normalized)) + list(schema_mirrors) + list(identity_mirrors) + list(freshness_mirrors) + list(idempotency_mirrors) + list(transaction_mirrors) + list(recovery_mirrors) + list(model_feature_mirrors) + list(config_snapshot_mirrors) + list(manual_override_mirrors)
        self._publish_mirrors(mirrors)
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        if elapsed_ms >= self.hot_path_log_warning_threshold_ms and str(category).lower() in self.hot_path_async_categories:
            try:
                diag = {
                    "schema_version": SCHEMA_VERSION,
                    "decision_id": normalized.get("decision_id", "NO_DECISION"),
                    "trade_id": normalized.get("trade_id", "NO_TRADE"),
                    "snapshot_id": normalized.get("snapshot_id", "NO_SNAPSHOT"),
                    "timestamp": datetime.now().isoformat(),
                    "category": category,
                    "elapsed_ms": round(elapsed_ms, 3),
                    "action": "MOVE_OR_KEEP_IN_SINGLE_WRITER_QUEUE",
                }
                self._append_store("log_router_sla", diag)
            except Exception:
                pass
        return path

    def _start_hot_path_worker(self) -> None:
        if self._hot_path_worker is not None:
            return
        self._hot_path_queue = queue.Queue(maxsize=max(100, self.hot_path_queue_maxsize))
        self._hot_path_worker = threading.Thread(target=self._hot_path_worker_loop, name="DecisionLogSingleWriter", daemon=True)
        self._hot_path_worker.start()

    def _hot_path_worker_loop(self) -> None:
        self._local.in_hot_path_worker = True
        while not self._hot_path_stop.is_set():
            self._drain_hot_path_queue(max_items=self.hot_path_flush_batch_size, wait_seconds=self.hot_path_flush_interval_seconds)
        self._drain_hot_path_queue(max_items=max(self.hot_path_flush_batch_size, 5000), wait_seconds=0)

    def _drain_hot_path_queue(self, max_items: int, wait_seconds: float) -> None:
        if self._hot_path_queue is None:
            return
        items: List[Tuple[str, Dict[str, Any]]] = []
        try:
            items.append(self._hot_path_queue.get(timeout=max(0.0, wait_seconds)))
        except queue.Empty:
            return
        for _ in range(max(0, max_items - 1)):
            try:
                items.append(self._hot_path_queue.get_nowait())
            except queue.Empty:
                break
        for category, record in items:
            try:
                self._log_sync(category, record)
                self._hot_path_written += 1
            except Exception:
                self._hot_path_dropped += 1
            finally:
                try:
                    self._hot_path_queue.task_done()
                except Exception:
                    pass

    def metrics(self) -> Dict[str, Any]:
        return {
            "hot_path_async_enabled": self.hot_path_async_enabled,
            "hot_path_queue_size": self._hot_path_queue.qsize() if self._hot_path_queue is not None else 0,
            "hot_path_enqueued": self._hot_path_enqueued,
            "hot_path_written": self._hot_path_written,
            "hot_path_dropped": self._hot_path_dropped,
            "mirror_queue_size": self._mirror_queue.qsize() if self._mirror_queue is not None else 0,
            "mirror_dropped": self._mirror_dropped,
        }

    def _publish_mirrors(self, mirrors: List[Tuple[str, Dict[str, Any]]]) -> None:
        if not self.mirror_enabled or not mirrors:
            return
        if self.market_fast_mode and self.mirror_write_mode in {"background", "async", "queued"} and self._mirror_queue is not None:
            for mirror_category, mirror_record in mirrors:
                try:
                    mirror_norm = self._normalize_record(mirror_category, dict(mirror_record))
                    mirror_norm.setdefault("mirror_write_mode", "BACKGROUND_QUEUE")
                    self._mirror_queue.put_nowait((mirror_category, mirror_norm))
                except queue.Full:
                    self._mirror_dropped += 1
                    break
                except Exception:
                    pass
            return
        for mirror_category, mirror_record in mirrors:
            self._write_mirror_sync(mirror_category, mirror_record)

    def _write_mirror_sync(self, mirror_category: str, mirror_record: Dict[str, Any]) -> None:
        try:
            # Mirror rows are already derived from fully stamped primary rows. Do not
            # re-run idempotency/transaction/recovery authorities here; doing so was
            # multiplying trading-cycle latency and rewriting ledgers on every mirror.
            mirror_norm = self._normalize_record(mirror_category, dict(mirror_record))
            mirror_norm, _ = self.schema_registry.canonicalize_record(mirror_category, mirror_norm)
            mirror_norm = self.time_authority.stamp_record(mirror_category, mirror_norm)
            mirror_norm = self.truth_publisher.stamp_record(mirror_category, mirror_norm)
            self._append_store(mirror_category, mirror_norm)
        except Exception:
            # Central publish mirroring must never break the original trading flow.
            pass

    def _start_mirror_worker(self) -> None:
        if self._mirror_worker is not None:
            return
        self._mirror_queue = queue.Queue(maxsize=max(100, self.mirror_queue_maxsize))
        self._mirror_worker = threading.Thread(target=self._mirror_worker_loop, name="UnifiedTruthMirrorWriter", daemon=True)
        self._mirror_worker.start()

    def _mirror_worker_loop(self) -> None:
        while not self._mirror_stop.is_set():
            self._drain_mirror_queue(max_items=self.mirror_flush_batch_size, wait_seconds=self.mirror_flush_interval_seconds)
        self._drain_mirror_queue(max_items=max(self.mirror_flush_batch_size, 1000), wait_seconds=0)

    def _drain_mirror_queue(self, max_items: int, wait_seconds: float) -> None:
        if self._mirror_queue is None:
            return
        items: List[Tuple[str, Dict[str, Any]]] = []
        try:
            item = self._mirror_queue.get(timeout=max(0.0, wait_seconds))
            items.append(item)
        except queue.Empty:
            return
        for _ in range(max(0, max_items - 1)):
            try:
                items.append(self._mirror_queue.get_nowait())
            except queue.Empty:
                break
        for category, record in items:
            self._write_mirror_sync(category, record)
            try:
                self._mirror_queue.task_done()
            except Exception:
                pass


    def flush(self, timeout: float = 5.0) -> Dict[str, Any]:
        """Deterministically drain LogRouter queues for tests and safe shutdown.

        Production can keep the hot-path and mirror writers asynchronous through
        config. Tests and process shutdown can call this method to guarantee that
        already accepted rows are persisted without turning normal market-scan
        logging into a blocking hot path.
        """
        deadline = time.time() + max(0.0, timeout)
        if self._hot_path_queue is not None:
            while self._hot_path_queue.unfinished_tasks and time.time() < deadline:
                self._drain_hot_path_queue(max_items=max(self.hot_path_flush_batch_size, 5000), wait_seconds=0)
                time.sleep(0.001)
        if self._mirror_queue is not None:
            while self._mirror_queue.unfinished_tasks and time.time() < deadline:
                self._drain_mirror_queue(max_items=max(self.mirror_flush_batch_size, 5000), wait_seconds=0)
                time.sleep(0.001)
        for authority in (self.idempotency_authority, self.transaction_authority):
            flush = getattr(authority, "flush", None)
            if callable(flush):
                try:
                    flush()
                except Exception:
                    pass
        return self.metrics()

    def flush_all(self, timeout: float = 5.0) -> Dict[str, Any]:
        return self.flush(timeout=timeout)

    def shutdown(self) -> None:
        try:
            self.flush(timeout=3.0)
        except Exception:
            pass
        try:
            self._hot_path_stop.set()
            if self._hot_path_worker is not None and self._hot_path_worker.is_alive():
                self._hot_path_worker.join(timeout=3.0)
        except Exception:
            pass
        try:
            self._mirror_stop.set()
            if self._mirror_worker is not None and self._mirror_worker.is_alive():
                self._mirror_worker.join(timeout=3.0)
        except Exception:
            pass
        for authority in (self.idempotency_authority, self.transaction_authority):
            flush = getattr(authority, "flush", None)
            if callable(flush):
                try:
                    flush()
                except Exception:
                    pass

    def _append_store(self, category: str, record: Dict[str, Any]):
        with self._append_lock:
            return self.store.append(category, record)

    def _get_setting(self, dotted: str, default: Any = None) -> Any:
        try:
            return self.settings.get(dotted, default)
        except Exception:
            return default

    def _normalize_record(self, category: str, record: Dict[str, Any]) -> Dict[str, Any]:
        r = dict(record)
        r.setdefault("schema_version", SCHEMA_VERSION)
        r.setdefault("decision_id", self._extract_id(r, "decision_id") or "NO_DECISION")
        r.setdefault("trade_id", self._extract_id(r, "trade_id") or "NO_TRADE")
        r.setdefault("snapshot_id", self._extract_id(r, "snapshot_id") or self._extract_id(r, "market_snapshot_id") or self._extract_id(r, "option_chain_snapshot_id") or str(uuid4()))
        r.setdefault("log_category", category)
        r.setdefault("logged_at", datetime.now().isoformat())
        r.setdefault("log_time_authority", "UNIFIED_TIME_AUTHORITY")
        # Explicitly ensure fields exist even if source passed None.
        for field in self.REQUIRED_FIELDS:
            if r.get(field) in (None, ""):
                r[field] = "NO_" + field.upper().replace("_ID", "") if field != "schema_version" else SCHEMA_VERSION
        return r

    def _extract_id(self, record: Dict[str, Any], key: str) -> str:
        v = record.get(key)
        if v:
            return str(v)
        # common nested shapes after dataclass serialization
        for nested_key in ("execution_plan", "risk_reward", "entry", "metadata"):
            nested = record.get(nested_key)
            if isinstance(nested, dict) and nested.get(key):
                return str(nested[key])
        return ""
