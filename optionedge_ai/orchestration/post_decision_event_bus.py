from __future__ import annotations

import queue
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Callable, Dict, Mapping, Optional


def _to_plain(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if hasattr(value, "to_dict"):
        try:
            return value.to_dict()
        except Exception:
            pass
    if hasattr(value, "__dataclass_fields__"):
        try:
            return asdict(value)
        except Exception:
            pass
    if isinstance(value, dict):
        return {str(k): _to_plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_to_plain(v) for v in value]
    if hasattr(value, "isoformat"):
        try:
            return value.isoformat()
        except Exception:
            pass
    return str(value)


@dataclass(frozen=True)
class DecisionLifecycleEvent:
    event_id: str
    decision_id: str
    cycle_id: str
    symbol: str
    event_type: str
    created_at: str
    created_at_monotonic: float
    mode: str = "UNKNOWN"
    decision_truth: Dict[str, Any] = field(default_factory=dict)
    scan_health_truth: Dict[str, Any] = field(default_factory=dict)
    decision_summary_payload: Dict[str, Any] = field(default_factory=dict)
    dashboard_payload_hint: Dict[str, Any] = field(default_factory=dict)
    alert_payload_hint: Dict[str, Any] = field(default_factory=dict)
    raw_decision_payload: Dict[str, Any] = field(default_factory=dict)
    data_truth_payload: Dict[str, Any] = field(default_factory=dict)
    risk_payload: Dict[str, Any] = field(default_factory=dict)
    portfolio_risk_payload: Dict[str, Any] = field(default_factory=dict)
    recovery_payload: Dict[str, Any] = field(default_factory=dict)
    observability_payload: Dict[str, Any] = field(default_factory=dict)
    late_decision_audit_only: bool = False
    alert_allowed: bool = True
    dashboard_update_allowed: bool = True
    export_allowed: bool = True
    schema_version: str = "v11_28_140"
    source_stage: str = "POST_DECISION_EVENT_BUS"
    correlation_id: str = ""
    parent_event_id: str = ""

    @classmethod
    def create(
        cls,
        *,
        decision_id: str,
        cycle_id: str,
        symbol: str,
        event_type: str,
        mode: str = "UNKNOWN",
        decision_truth: Optional[Dict[str, Any]] = None,
        scan_health_truth: Optional[Dict[str, Any]] = None,
        decision_summary_payload: Optional[Dict[str, Any]] = None,
        dashboard_payload_hint: Optional[Dict[str, Any]] = None,
        alert_payload_hint: Optional[Dict[str, Any]] = None,
        raw_decision_payload: Optional[Dict[str, Any]] = None,
        data_truth_payload: Optional[Dict[str, Any]] = None,
        risk_payload: Optional[Dict[str, Any]] = None,
        portfolio_risk_payload: Optional[Dict[str, Any]] = None,
        recovery_payload: Optional[Dict[str, Any]] = None,
        observability_payload: Optional[Dict[str, Any]] = None,
        late_decision_audit_only: bool = False,
        alert_allowed: bool = True,
        dashboard_update_allowed: bool = True,
        export_allowed: bool = True,
        source_stage: str = "POST_DECISION_EVENT_BUS",
        parent_event_id: str = "",
    ) -> "DecisionLifecycleEvent":
        event_id = f"PDE-{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}-{uuid.uuid4().hex[:8]}"
        return cls(
            event_id=event_id,
            decision_id=str(decision_id or "NO_DECISION"),
            cycle_id=str(cycle_id or ""),
            symbol=str(symbol or "UNKNOWN"),
            event_type=str(event_type or "UNKNOWN"),
            created_at=datetime.now().isoformat(),
            created_at_monotonic=time.monotonic(),
            mode=str(mode or "UNKNOWN"),
            decision_truth=_to_plain(decision_truth or {}),
            scan_health_truth=_to_plain(scan_health_truth or {}),
            decision_summary_payload=_to_plain(decision_summary_payload or {}),
            dashboard_payload_hint=_to_plain(dashboard_payload_hint or {}),
            alert_payload_hint=_to_plain(alert_payload_hint or {}),
            raw_decision_payload=_to_plain(raw_decision_payload or {}),
            data_truth_payload=_to_plain(data_truth_payload or {}),
            risk_payload=_to_plain(risk_payload or {}),
            portfolio_risk_payload=_to_plain(portfolio_risk_payload or {}),
            recovery_payload=_to_plain(recovery_payload or {}),
            observability_payload=_to_plain(observability_payload or {}),
            late_decision_audit_only=bool(late_decision_audit_only),
            alert_allowed=bool(alert_allowed),
            dashboard_update_allowed=bool(dashboard_update_allowed),
            export_allowed=bool(export_allowed),
            source_stage=str(source_stage or "POST_DECISION_EVENT_BUS"),
            correlation_id=str(decision_id or event_id),
            parent_event_id=str(parent_event_id or ""),
        )

    def to_dict(self) -> Dict[str, Any]:
        return _to_plain(asdict(self))


@dataclass(frozen=True)
class PostDecisionEnqueueResult:
    accepted: bool
    reason: str
    queue_size: int
    max_queue_size: int
    dropped_count: int
    rejected_count: int
    enqueue_elapsed_ms: float
    queue_lag_ms: float
    backpressure: bool
    event_id: str
    decision_id: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class PostDecisionEventBus:
    """Bounded, non-blocking post-decision observability queue.

    Scanner threads should only call try_enqueue().  The worker performs best-effort
    observability sinks and never mutates DecisionTruth or ScanHealthTruth.
    """

    def __init__(
        self,
        *,
        handler: Callable[[DecisionLifecycleEvent], None],
        max_queue_size: int = 1000,
        enqueue_timeout_ms: int = 5,
        worker_name: str = "PostDecisionEventBus",
        auto_start: bool = True,
    ) -> None:
        self._handler = handler
        self._queue: queue.Queue[DecisionLifecycleEvent] = queue.Queue(maxsize=max(1, int(max_queue_size or 1)))
        self._enqueue_timeout_ms = max(0, int(enqueue_timeout_ms or 0))
        self._worker_name = worker_name
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._accepted = 0
        self._rejected = 0
        self._dropped = 0
        self._processed = 0
        self._failed = 0
        self._last_error = ""
        if auto_start:
            self.start()

    def start(self) -> None:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._thread = threading.Thread(target=self._worker_loop, name=self._worker_name, daemon=True)
            self._thread.start()

    def try_enqueue(self, event: DecisionLifecycleEvent, timeout_ms: Optional[int] = None) -> PostDecisionEnqueueResult:
        started = time.perf_counter()
        timeout = self._enqueue_timeout_ms if timeout_ms is None else max(0, int(timeout_ms or 0))
        accepted = False
        reason = "ACCEPTED"
        backpressure = False
        try:
            self._queue.put(event, block=True, timeout=timeout / 1000.0)
            accepted = True
            with self._lock:
                self._accepted += 1
        except queue.Full:
            reason = "POST_DECISION_QUEUE_BACKPRESSURE"
            backpressure = True
            with self._lock:
                self._rejected += 1
                self._dropped += 1
        except Exception as exc:
            reason = f"POST_DECISION_EVENT_REJECTED:{type(exc).__name__}"
            backpressure = True
            with self._lock:
                self._rejected += 1
                self._dropped += 1
                self._last_error = repr(exc)
        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 3)
        counters = self.metrics()
        return PostDecisionEnqueueResult(
            accepted=accepted,
            reason=reason,
            queue_size=counters["post_decision_event_queue_size"],
            max_queue_size=counters["post_decision_event_queue_max_size"],
            dropped_count=counters["post_decision_event_queue_drop_count"],
            rejected_count=counters["post_decision_event_queue_rejected"],
            enqueue_elapsed_ms=elapsed_ms,
            queue_lag_ms=counters["post_decision_event_queue_lag_ms"],
            backpressure=backpressure,
            event_id=getattr(event, "event_id", ""),
            decision_id=getattr(event, "decision_id", ""),
        )

    def _worker_loop(self) -> None:
        while not self._stop_event.is_set() or not self._queue.empty():
            try:
                event = self._queue.get(timeout=0.1)
            except queue.Empty:
                continue
            try:
                with self._lock:
                    self._last_queue_lag_ms = round(max(0.0, (time.monotonic() - float(getattr(event, "created_at_monotonic", time.monotonic()) or time.monotonic())) * 1000.0), 3)
                self._handler(event)
                with self._lock:
                    self._processed += 1
            except Exception as exc:
                with self._lock:
                    self._failed += 1
                    self._last_error = repr(exc)
            finally:
                try:
                    self._queue.task_done()
                except Exception:
                    pass

    def drain(self, timeout_ms: int = 1000) -> bool:
        deadline = time.perf_counter() + max(0, int(timeout_ms or 0)) / 1000.0
        while not self._queue.empty() and time.perf_counter() < deadline:
            time.sleep(0.01)
        return self._queue.empty()

    def stop(self, drain_timeout_ms: int = 1000) -> None:
        self._stop_event.set()
        self.drain(drain_timeout_ms)
        thread = self._thread
        if thread and thread.is_alive():
            thread.join(timeout=max(0.001, int(drain_timeout_ms or 0) / 1000.0))

    def metrics(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "post_decision_event_queue_size": self._queue.qsize(),
                "post_decision_event_queue_max_size": self._queue.maxsize,
                "post_decision_event_queue_accepted": self._accepted,
                "post_decision_event_queue_rejected": self._rejected,
                "post_decision_event_queue_drop_count": self._dropped,
                "post_decision_event_worker_processed": self._processed,
                "post_decision_event_worker_failed": self._failed,
                "post_decision_event_backpressure": self._rejected > 0,
                "post_decision_event_queue_lag_ms": getattr(self, "_last_queue_lag_ms", 0.0),
                "post_decision_worker_last_error": self._last_error,
                "post_decision_worker_alive": bool(self._thread and self._thread.is_alive()),
                "post_decision_drain_pending_count": self._queue.qsize(),
                "post_decision_event_schema_version": "v11_28_140",
            }


@dataclass(frozen=True)
class PublisherChannelConfig:
    name: str
    max_queue_size: int = 1000
    enqueue_timeout_ms: int = 1
    drop_policy: str = "DROP_NEW"
    critical: bool = False


@dataclass(frozen=True)
class PublisherEnqueueResult:
    channel: str
    accepted: bool
    reason: str
    queue_size: int
    max_queue_size: int
    dropped_count: int
    compressed_count: int
    enqueue_elapsed_ms: float
    queue_lag_ms: float
    brownout: bool

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class _PublisherChannel:
    def __init__(
        self,
        config: PublisherChannelConfig,
        handler: Callable[[Mapping[str, Any]], None],
        *,
        worker_name: str,
        auto_start: bool = True,
    ) -> None:
        self.config = config
        self._handler = handler
        self._queue: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=max(1, int(config.max_queue_size or 1)))
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._worker_name = worker_name
        self._lock = threading.Lock()
        self._accepted = 0
        self._dropped = 0
        self._compressed = 0
        self._processed = 0
        self._failed = 0
        self._last_error = ""
        self._last_queue_lag_ms = 0.0
        self._brownout = False
        if auto_start:
            self.start()

    def start(self) -> None:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._thread = threading.Thread(target=self._worker_loop, name=self._worker_name, daemon=True)
            self._thread.start()

    def try_publish(self, payload: Mapping[str, Any], timeout_ms: int | None = None) -> PublisherEnqueueResult:
        started = time.perf_counter()
        timeout = self.config.enqueue_timeout_ms if timeout_ms is None else max(0, int(timeout_ms or 0))
        item = dict(payload or {})
        item.setdefault("publisher_channel", self.config.name)
        item.setdefault("publisher_created_at", datetime.now().isoformat(timespec="milliseconds"))
        item.setdefault("_publisher_created_monotonic", time.monotonic())
        accepted = False
        reason = "ACCEPTED"
        try:
            self._queue.put(item, block=timeout > 0, timeout=timeout / 1000.0 if timeout > 0 else 0.0)
            accepted = True
            with self._lock:
                self._accepted += 1
        except queue.Full:
            reason = self._handle_full_queue(item)
            accepted = reason in {"ACCEPTED_AFTER_DROP_OLDEST", "ACCEPTED_COMPRESSED"}
        except Exception as exc:
            reason = f"PUBLISHER_QUEUE_REJECTED:{type(exc).__name__}"
            with self._lock:
                self._dropped += 1
                self._last_error = repr(exc)
                self._brownout = True
        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 3)
        metrics = self.metrics()
        return PublisherEnqueueResult(
            channel=self.config.name,
            accepted=accepted,
            reason=reason,
            queue_size=metrics[f"{self.config.name}_queue_size"],
            max_queue_size=metrics[f"{self.config.name}_queue_capacity"],
            dropped_count=metrics[f"{self.config.name}_events_dropped"],
            compressed_count=metrics[f"{self.config.name}_events_compressed"],
            enqueue_elapsed_ms=elapsed_ms,
            queue_lag_ms=metrics[f"{self.config.name}_queue_lag_ms"],
            brownout=metrics[f"{self.config.name}_brownout"],
        )

    def _handle_full_queue(self, item: dict[str, Any]) -> str:
        policy = str(self.config.drop_policy or "DROP_NEW").upper()
        if self.config.critical:
            with self._lock:
                self._dropped += 1
                self._brownout = True
            return "CRITICAL_PUBLISHER_QUEUE_FULL"
        if policy == "DROP_OLDEST":
            try:
                self._queue.get_nowait()
                self._queue.task_done()
                self._queue.put_nowait(item)
                with self._lock:
                    self._dropped += 1
                    self._accepted += 1
                    self._brownout = True
                return "ACCEPTED_AFTER_DROP_OLDEST"
            except Exception as exc:
                with self._lock:
                    self._dropped += 1
                    self._last_error = repr(exc)
                    self._brownout = True
                return "PUBLISHER_QUEUE_BACKPRESSURE"
        if policy == "COMPRESS":
            compact = {
                "publisher_channel": self.config.name,
                "event_type": "COMPRESSED_PUBLISHER_EVENT",
                "reason": "PUBLISHER_QUEUE_FULL",
                "compressed_original_event_type": item.get("event_type"),
                "decision_id": item.get("decision_id"),
                "snapshot_id": item.get("snapshot_id"),
                "symbol": item.get("symbol") or item.get("instrument"),
                "publisher_created_at": datetime.now().isoformat(timespec="milliseconds"),
                "_publisher_created_monotonic": time.monotonic(),
            }
            try:
                self._queue.get_nowait()
                self._queue.task_done()
                self._queue.put_nowait(compact)
                with self._lock:
                    self._compressed += 1
                    self._accepted += 1
                    self._brownout = True
                return "ACCEPTED_COMPRESSED"
            except Exception as exc:
                with self._lock:
                    self._dropped += 1
                    self._last_error = repr(exc)
                    self._brownout = True
                return "PUBLISHER_QUEUE_BACKPRESSURE"
        with self._lock:
            self._dropped += 1
            self._brownout = True
        return "PUBLISHER_QUEUE_BACKPRESSURE"

    def _worker_loop(self) -> None:
        while not self._stop_event.is_set() or not self._queue.empty():
            try:
                payload = self._queue.get(timeout=0.1)
            except queue.Empty:
                continue
            try:
                created = float(payload.pop("_publisher_created_monotonic", time.monotonic()) or time.monotonic())
                with self._lock:
                    self._last_queue_lag_ms = round(max(0.0, (time.monotonic() - created) * 1000.0), 3)
                self._handler(payload)
                with self._lock:
                    self._processed += 1
            except Exception as exc:
                with self._lock:
                    self._failed += 1
                    self._last_error = repr(exc)
                    self._brownout = True
            finally:
                try:
                    self._queue.task_done()
                except Exception:
                    pass

    def metrics(self) -> Dict[str, Any]:
        name = self.config.name
        with self._lock:
            return {
                f"{name}_queue_size": self._queue.qsize(),
                f"{name}_queue_capacity": self._queue.maxsize,
                f"{name}_queue_lag_ms": self._last_queue_lag_ms,
                f"{name}_events_accepted": self._accepted,
                f"{name}_events_dropped": self._dropped,
                f"{name}_events_compressed": self._compressed,
                f"{name}_worker_processed": self._processed,
                f"{name}_worker_failed": self._failed,
                f"{name}_last_error": self._last_error,
                f"{name}_brownout": self._brownout,
                f"{name}_worker_alive": bool(self._thread and self._thread.is_alive()),
            }

    def stop(self, drain_timeout_ms: int = 1000) -> None:
        self._stop_event.set()
        deadline = time.perf_counter() + max(0, int(drain_timeout_ms or 0)) / 1000.0
        while not self._queue.empty() and time.perf_counter() < deadline:
            time.sleep(0.01)
        thread = self._thread
        if thread and thread.is_alive():
            thread.join(timeout=max(0.001, int(drain_timeout_ms or 0) / 1000.0))


class AsyncPublisherHub:
    """Bulkheaded bounded publisher queues for cold-path side effects.

    The hot decision path publishes compact events only.  Dashboard, replay,
    report, audit and alert delivery each get independent queues and brownout
    metrics so one slow sink cannot add latency to trading-core decisioning.
    """

    DEFAULT_CONFIGS = (
        PublisherChannelConfig("dashboard", max_queue_size=500, enqueue_timeout_ms=1, drop_policy="COMPRESS"),
        PublisherChannelConfig("report", max_queue_size=250, enqueue_timeout_ms=1, drop_policy="DROP_OLDEST"),
        PublisherChannelConfig("replay", max_queue_size=1000, enqueue_timeout_ms=1, drop_policy="DROP_OLDEST"),
        PublisherChannelConfig("alert", max_queue_size=250, enqueue_timeout_ms=1, drop_policy="DROP_NEW"),
        PublisherChannelConfig("audit", max_queue_size=1000, enqueue_timeout_ms=1, drop_policy="DROP_NEW", critical=True),
    )

    def __init__(
        self,
        *,
        handlers: Mapping[str, Callable[[Mapping[str, Any]], None]] | None = None,
        configs: Mapping[str, PublisherChannelConfig] | None = None,
        auto_start: bool = True,
    ) -> None:
        self._channels: dict[str, _PublisherChannel] = {}
        handlers = dict(handlers or {})
        config_map = {cfg.name: cfg for cfg in self.DEFAULT_CONFIGS}
        config_map.update(dict(configs or {}))
        for name, cfg in config_map.items():
            handler = handlers.get(name) or (lambda payload: None)
            self._channels[name] = _PublisherChannel(
                cfg,
                handler,
                worker_name=f"AsyncPublisherHub-{name}",
                auto_start=auto_start,
            )

    def publish(self, channel: str, payload: Mapping[str, Any], timeout_ms: int | None = None) -> PublisherEnqueueResult:
        key = str(channel or "").lower()
        if key not in self._channels:
            return PublisherEnqueueResult(
                channel=key or "UNKNOWN",
                accepted=False,
                reason="UNKNOWN_PUBLISHER_CHANNEL",
                queue_size=0,
                max_queue_size=0,
                dropped_count=0,
                compressed_count=0,
                enqueue_elapsed_ms=0.0,
                queue_lag_ms=0.0,
                brownout=True,
            )
        return self._channels[key].try_publish(payload, timeout_ms=timeout_ms)

    def metrics(self) -> Dict[str, Any]:
        out: dict[str, Any] = {
            "async_publisher_hub_schema_version": "async_publisher_hub.v1",
            "dashboard_queue_lag_ms": 0.0,
            "audit_queue_lag_ms": 0.0,
            "repair_queue_lag_ms": 0.0,
            "alert_queue_lag_ms": 0.0,
            "replay_queue_lag_ms": 0.0,
            "publisher_brownout": False,
        }
        for name, channel in self._channels.items():
            metrics = channel.metrics()
            out.update(metrics)
            out[f"{name}_queue_lag"] = metrics.get(f"{name}_queue_lag_ms", 0.0)
            if name in {"dashboard", "audit", "alert", "replay"}:
                out[f"{name}_queue_lag_ms"] = metrics.get(f"{name}_queue_lag_ms", 0.0)
            out["publisher_brownout"] = bool(out["publisher_brownout"] or metrics.get(f"{name}_brownout"))
        return out

    def stop(self, drain_timeout_ms: int = 1000) -> None:
        for channel in self._channels.values():
            channel.stop(drain_timeout_ms=drain_timeout_ms)
