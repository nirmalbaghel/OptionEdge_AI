from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import asdict, dataclass, field, replace
from enum import IntEnum
from typing import Any, Deque, Dict, Iterable, Mapping, Optional
import hashlib
import time
import uuid


_SECRET_KEYS = ("api_key", "access_token", "token", "secret", "password", "authorization", "auth")


def _redact_text(value: Any) -> str:
    text = str(value or "")
    lowered = text.lower()
    if any(k in lowered for k in _SECRET_KEYS):
        return "<REDACTED>"
    return text


def _redact_mapping(payload: Mapping[str, Any] | None) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for key, value in dict(payload or {}).items():
        key_s = str(key)
        if any(secret in key_s.lower() for secret in _SECRET_KEYS):
            out[key_s] = "<REDACTED>"
        elif isinstance(value, Mapping):
            out[key_s] = _redact_mapping(value)
        elif isinstance(value, (list, tuple)):
            out[key_s] = [(_redact_mapping(v) if isinstance(v, Mapping) else (_redact_text(v) if isinstance(v, str) else v)) for v in value]
        elif isinstance(value, str):
            out[key_s] = _redact_text(value)
        else:
            out[key_s] = value
    return out


class ApiRepairPriority(IntEnum):
    P0_BROKER_ORDER_TRUTH = 0
    P1_SELECTED_LEG_QUOTE_DEPTH = 1
    P2_OPTION_CHAIN_COVERAGE = 2
    P3_HISTORICAL_MTF_BACKFILL = 3
    P4_DASHBOARD_REPORT_REFRESH = 4


class RepairCircuitState:
    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"


REPAIR_REASON_CODES = {
    "DATA_NOT_READY_REPAIR_QUEUED",
    "SYSTEM_DEGRADED_REPAIR_CIRCUIT_OPEN",
    "REPAIR_CIRCUIT_OPEN",
    "REPAIR_RATE_LIMITED",
    "REPAIR_DEDUPED",
    "REPAIR_RETRY_BUDGET_EXHAUSTED",
    "REPAIR_TIMEOUT",
    "REPAIR_OUTPUT_REJECTED",
    "REPAIR_INVALID_REQUEST",
    "REPAIR_SUPERSEDED",
    "CURRENT_DECISION_REPAIR_WAIT_FORBIDDEN",
    "SELECTED_LEG_REPAIR_QUEUED",
    "OPTION_CHAIN_COVERAGE_REPAIR_QUEUED",
    "HISTORICAL_MTF_REPAIR_QUEUED",
    "BROKER_TRUTH_REPAIR_QUEUED",
}


REPAIR_KIND_CONTRACTS: Dict[str, Dict[str, Any]] = {
    "BROKER_TRUTH_SYNC": {"priority": ApiRepairPriority.P0_BROKER_ORDER_TRUTH, "domain": "BROKER_TRUTH", "circuit_domain": "broker_order_truth", "timeout_ms": 500},
    "ORDER_TRUTH_SYNC": {"priority": ApiRepairPriority.P0_BROKER_ORDER_TRUTH, "domain": "BROKER_TRUTH", "circuit_domain": "broker_order_truth", "timeout_ms": 500},
    "BROKER_ORDER_POSITION_SYNC": {"priority": ApiRepairPriority.P0_BROKER_ORDER_TRUTH, "domain": "BROKER_TRUTH", "circuit_domain": "broker_order_truth", "timeout_ms": 750},
    "BROKER_TRUTH_REPAIR": {"priority": ApiRepairPriority.P0_BROKER_ORDER_TRUTH, "domain": "BROKER_TRUTH", "circuit_domain": "broker_order_truth", "timeout_ms": 750},
    "SELECTED_LEG_QUOTE_DEPTH": {"priority": ApiRepairPriority.P1_SELECTED_LEG_QUOTE_DEPTH, "domain": "QUOTE_DEPTH", "circuit_domain": "selected_leg_quote_depth", "timeout_ms": 300},
    "SELECTED_LEG_QUOTE_DEPTH_REPAIR": {"priority": ApiRepairPriority.P1_SELECTED_LEG_QUOTE_DEPTH, "domain": "QUOTE_DEPTH", "circuit_domain": "selected_leg_quote_depth", "timeout_ms": 500},
    "MISSING_QUOTE_REPAIR": {"priority": ApiRepairPriority.P1_SELECTED_LEG_QUOTE_DEPTH, "domain": "QUOTE_DEPTH", "circuit_domain": "selected_leg_quote_depth", "timeout_ms": 300},
    "OPTION_CHAIN_COVERAGE": {"priority": ApiRepairPriority.P2_OPTION_CHAIN_COVERAGE, "domain": "OPTION_CHAIN", "circuit_domain": "option_chain_coverage", "timeout_ms": 750},
    "OPTION_CHAIN_COVERAGE_REPAIR": {"priority": ApiRepairPriority.P2_OPTION_CHAIN_COVERAGE, "domain": "OPTION_CHAIN", "circuit_domain": "option_chain_coverage", "timeout_ms": 750},
    "HISTORICAL_MTF_BACKFILL": {"priority": ApiRepairPriority.P3_HISTORICAL_MTF_BACKFILL, "domain": "MTF_BACKFILL", "circuit_domain": "historical_mtf_backfill", "timeout_ms": 1200},
    "HISTORICAL_MTF_REPAIR": {"priority": ApiRepairPriority.P3_HISTORICAL_MTF_BACKFILL, "domain": "MTF_BACKFILL", "circuit_domain": "historical_mtf_backfill", "timeout_ms": 1200},
    "DASHBOARD_REPORT_REFRESH": {"priority": ApiRepairPriority.P4_DASHBOARD_REPORT_REFRESH, "domain": "DASHBOARD_REPORT", "circuit_domain": "dashboard_report_refresh", "timeout_ms": 1500},
    # Legacy aliases kept to preserve Phase 1-5/architecture regression tests while
    # still normalizing all runtime repair into the Phase-6 scheduler contracts.
    "REFRESH": {"priority": ApiRepairPriority.P4_DASHBOARD_REPORT_REFRESH, "domain": "DASHBOARD_REPORT", "circuit_domain": "dashboard_report_refresh", "timeout_ms": 1500},
    "QUOTE_DEPTH": {"priority": ApiRepairPriority.P1_SELECTED_LEG_QUOTE_DEPTH, "domain": "QUOTE_DEPTH", "circuit_domain": "selected_leg_quote_depth", "timeout_ms": 500},
    "SYNC": {"priority": ApiRepairPriority.P0_BROKER_ORDER_TRUTH, "domain": "BROKER_TRUTH", "circuit_domain": "broker_order_truth", "timeout_ms": 750},
}


@dataclass(frozen=True)
class ApiRepairRequest:
    priority: ApiRepairPriority
    domain: str
    repair_kind: str
    dedupe_key: str
    payload: Mapping[str, Any] = field(default_factory=dict)
    timeout_ms: int = 750
    max_retries: int = 2
    created_monotonic: float = field(default_factory=time.monotonic)
    request_id: str = field(default_factory=lambda: f"REP-{uuid.uuid4().hex[:12]}")
    symbol: str = ""
    instrument_token: str = ""
    tradingsymbol: str = ""
    not_before_monotonic: float = 0.0
    retry_budget: int | None = None
    circuit_domain: str = ""
    causation_id: str = ""
    correlation_id: str = ""
    created_from_snapshot_id: str = ""
    requested_by_component: str = "UNKNOWN"
    current_decision_wait_allowed: bool = False
    fingerprint: str = ""
    supersedes_key: str = ""
    dedupe_key_was_missing: bool = field(default=False, init=False)

    def __post_init__(self) -> None:
        missing_dedupe = not str(self.dedupe_key or "").strip()
        object.__setattr__(self, "dedupe_key_was_missing", missing_dedupe)
        object.__setattr__(self, "priority", self.priority if isinstance(self.priority, ApiRepairPriority) else ApiRepairPriority(int(self.priority)))
        object.__setattr__(self, "domain", str(self.domain or "UNKNOWN").upper())
        object.__setattr__(self, "repair_kind", str(self.repair_kind or "UNKNOWN").upper())
        # Keep a generated key internally so result/report serialization remains safe,
        # but preserve dedupe_key_was_missing so scheduler validation can reject
        # ambiguous runtime repairs instead of silently accepting them.
        object.__setattr__(self, "dedupe_key", str(self.dedupe_key or f"{self.repair_kind}:MISSING_DEDUPE:{uuid.uuid4().hex[:8]}"))
        object.__setattr__(self, "timeout_ms", max(1, int(self.timeout_ms or 1)))
        budget = self.retry_budget if self.retry_budget is not None else self.max_retries
        object.__setattr__(self, "retry_budget", max(0, int(budget or 0)))
        object.__setattr__(self, "max_retries", max(0, int(self.max_retries if self.max_retries is not None else self.retry_budget or 0)))
        object.__setattr__(self, "symbol", str(self.symbol or self.payload.get("symbol", "") or ""))
        object.__setattr__(self, "instrument_token", str(self.instrument_token or self.payload.get("instrument_token", "") or ""))
        object.__setattr__(self, "tradingsymbol", str(self.tradingsymbol or self.payload.get("tradingsymbol", "") or ""))
        if not self.circuit_domain:
            contract = REPAIR_KIND_CONTRACTS.get(self.repair_kind, {})
            object.__setattr__(self, "circuit_domain", str(contract.get("circuit_domain") or self.domain).lower())
        if not self.fingerprint:
            raw = f"{self.priority.name}|{self.domain}|{self.repair_kind}|{self.dedupe_key}|{self.symbol}|{self.instrument_token}|{self.tradingsymbol}"
            object.__setattr__(self, "fingerprint", hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16])

    def ready(self, now: float | None = None) -> bool:
        return float(self.not_before_monotonic or 0.0) <= float(now if now is not None else time.monotonic())

    def to_dict(self) -> Dict[str, Any]:
        out = asdict(self)
        out["priority"] = self.priority.name
        out["priority_rank"] = int(self.priority)
        out["payload"] = _redact_mapping(self.payload)
        return out


@dataclass(frozen=True)
class ApiRepairSubmitResult:
    accepted: bool
    reason: str
    dedupe_key: str
    request_id: str = ""
    priority: str = ""
    queue_size: int = 0
    queue_capacity: int = 0
    circuit_state: str = "CLOSED"
    queue_lag_ms: float = 0.0
    repair_queued: bool = False
    current_decision_waited_for_repair: bool = False
    current_decision_waits_for_repair: bool = False
    circuit_domain: str = ""
    domain: str = ""
    retry_budget: int = 0
    dedupe_count: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class CircuitState:
    state: str = RepairCircuitState.CLOSED
    failure_count: int = 0
    success_count: int = 0
    consecutive_failures: int = 0
    opened_at_monotonic: float = 0.0
    opened_until_monotonic: float = 0.0
    half_open_probe_at_monotonic: float = 0.0
    next_retry_at_monotonic: float = 0.0
    last_error: str = ""
    rolling_latency_ms: float = 0.0
    rolling_failure_rate: float = 0.0

    def allow(self, now: float | None = None) -> bool:
        now = float(now if now is not None else time.monotonic())
        if self.state != RepairCircuitState.OPEN:
            return True
        if now >= self.opened_until_monotonic:
            self.state = RepairCircuitState.HALF_OPEN
            self.half_open_probe_at_monotonic = now
            return True
        return False

    def mark_success(self, latency_ms: float = 0.0) -> None:
        self.state = RepairCircuitState.CLOSED
        self.success_count += 1
        self.failure_count = 0
        self.consecutive_failures = 0
        self.last_error = ""
        self.rolling_latency_ms = round((self.rolling_latency_ms * 0.8) + (float(latency_ms or 0.0) * 0.2), 3)
        self.rolling_failure_rate = round(self.rolling_failure_rate * 0.8, 4)

    def mark_failure(self, error: str, *, threshold: int, cooldown_seconds: float) -> None:
        now = time.monotonic()
        self.failure_count += 1
        self.consecutive_failures += 1
        self.last_error = str(error or "REPAIR_FAILED")
        self.rolling_failure_rate = min(1.0, round((self.rolling_failure_rate * 0.8) + 0.2, 4))
        if self.consecutive_failures >= max(1, int(threshold or 1)):
            self.state = RepairCircuitState.OPEN
            self.opened_at_monotonic = now
            self.opened_until_monotonic = now + max(0.1, float(cooldown_seconds or 0.1))
            self.next_retry_at_monotonic = self.opened_until_monotonic

    def to_dict(self) -> Dict[str, Any]:
        return {
            "state": self.state,
            "failure_count": self.failure_count,
            "success_count": self.success_count,
            "consecutive_failures": self.consecutive_failures,
            "opened_at_monotonic": self.opened_at_monotonic,
            "opened_until_monotonic": self.opened_until_monotonic,
            "half_open_probe_at_monotonic": self.half_open_probe_at_monotonic,
            "next_retry_at_monotonic": self.next_retry_at_monotonic,
            "last_error": self.last_error,
            "rolling_latency_ms": self.rolling_latency_ms,
            "rolling_failure_rate": self.rolling_failure_rate,
        }


class ApiRepairScheduler:
    """Scheduler-owned repair lane for all live runtime REST repair.

    Phase-6 invariant: callers may enqueue future-state repair requests, but the
    scheduler never allows the current decision thread to wait for repair output.
    """

    def __init__(
        self,
        *,
        capacity: int = 500,
        circuit_failure_threshold: int = 3,
        circuit_cooldown_seconds: float = 10.0,
        default_batch_window_ms: float = 25.0,
        max_batch_size: int = 50,
        per_domain_rate_limit: int = 60,
        rate_limit_window_seconds: float = 60.0,
    ) -> None:
        self.capacity = max(1, int(capacity or 1))
        self.circuit_failure_threshold = max(1, int(circuit_failure_threshold or 1))
        self.circuit_cooldown_seconds = max(0.1, float(circuit_cooldown_seconds or 10.0))
        self.default_batch_window_ms = max(0.0, float(default_batch_window_ms or 0.0))
        self.max_batch_size = max(1, int(max_batch_size or 1))
        self.per_domain_rate_limit = max(1, int(per_domain_rate_limit or 1))
        self.rate_limit_window_seconds = max(1.0, float(rate_limit_window_seconds or 60.0))
        self._queues: Dict[ApiRepairPriority, Deque[ApiRepairRequest]] = {priority: deque() for priority in ApiRepairPriority}
        self._dedupe: set[str] = set()
        self._dedupe_counts: Dict[str, int] = defaultdict(int)
        self._dedupe_metadata: Dict[str, Dict[str, Any]] = defaultdict(dict)
        self._supersession_index: Dict[str, str] = {}
        self._last_batch_size = 0
        self._last_batch_wait_ms = 0.0
        self._circuit_open_reject_count = 0
        self._retry_used: Dict[str, int] = {}
        self._circuits: Dict[str, CircuitState] = {domain: CircuitState() for domain in (
            "broker_quote", "selected_leg_quote_depth", "option_chain_coverage", "historical_mtf_backfill", "broker_order_truth", "dashboard_report_refresh"
        )}
        self._domain_attempts: Dict[str, Deque[float]] = defaultdict(deque)
        self._accepted = 0
        self._rejected = 0
        self._deduped = 0
        self._dropped_low_priority = 0
        self._completed = 0
        self._failed = 0
        self._timeouts = 0
        self._rate_limited = 0
        self._execution_deferred = 0
        self._execution_circuit_deferred = 0
        self._execution_rate_limit_deferred = 0
        self._circuit_open_count = 0
        self._micro_batch_flush_count = 0
        self._repair_output_state_store_write_count = 0
        self._repair_output_rejected_count = 0
        self._requests_by_domain: Dict[str, int] = defaultdict(int)
        self._attempt_count = 0
        self._success_count = 0
        self._failure_count = 0
        self._retry_budget_exhausted_count = 0
        self._last_results: Deque[Dict[str, Any]] = deque(maxlen=100)

    def submit_repair(
        self,
        *,
        repair_kind: str,
        dedupe_key: str,
        payload: Mapping[str, Any] | None = None,
        domain: str | None = None,
        priority: ApiRepairPriority | int | None = None,
        timeout_ms: int | None = None,
        max_retries: int = 2,
        retry_budget: int | None = None,
        not_before_monotonic: float = 0.0,
        circuit_domain: str | None = None,
        causation_id: str = "",
        correlation_id: str = "",
        created_from_snapshot_id: str = "",
        requested_by_component: str = "UNKNOWN",
        current_decision_wait_allowed: bool = False,
        symbol: str = "",
        instrument_token: str = "",
        tradingsymbol: str = "",
        supersedes_key: str = "",
    ) -> ApiRepairSubmitResult:
        kind = str(repair_kind or "UNKNOWN").upper()
        contract = REPAIR_KIND_CONTRACTS.get(kind, {})
        resolved_priority = priority if priority is not None else contract.get("priority", ApiRepairPriority.P4_DASHBOARD_REPORT_REFRESH)
        if not isinstance(resolved_priority, ApiRepairPriority):
            resolved_priority = ApiRepairPriority(int(resolved_priority))
        payload_map = dict(payload or {})
        request = ApiRepairRequest(
            priority=resolved_priority,
            domain=str(domain or contract.get("domain") or kind or "UNKNOWN").upper(),
            repair_kind=kind,
            dedupe_key=str(dedupe_key or f"{kind}:{uuid.uuid4().hex[:8]}"),
            payload=payload_map,
            timeout_ms=int(timeout_ms or contract.get("timeout_ms") or 750),
            max_retries=max(0, int(max_retries or 0)),
            retry_budget=retry_budget,
            not_before_monotonic=float(not_before_monotonic or 0.0),
            circuit_domain=str(circuit_domain or contract.get("circuit_domain") or ""),
            causation_id=causation_id,
            correlation_id=correlation_id,
            created_from_snapshot_id=created_from_snapshot_id or str(payload_map.get("snapshot_id", "") or ""),
            requested_by_component=requested_by_component,
            current_decision_wait_allowed=bool(current_decision_wait_allowed),
            symbol=symbol,
            instrument_token=instrument_token,
            tradingsymbol=tradingsymbol,
            supersedes_key=supersedes_key,
        )
        return self.submit(request)

    def _validate_request(self, request: ApiRepairRequest) -> str:
        if not str(request.repair_kind or "").strip() or request.repair_kind == "UNKNOWN":
            return "REPAIR_INVALID_REQUEST:REPAIR_KIND_REQUIRED"
        if request.repair_kind not in REPAIR_KIND_CONTRACTS:
            return f"REPAIR_INVALID_REQUEST:UNREGISTERED_REPAIR_KIND:{request.repair_kind}"
        if bool(getattr(request, "dedupe_key_was_missing", False)) or not str(request.dedupe_key or "").strip():
            return "REPAIR_INVALID_REQUEST:DEDUPE_KEY_REQUIRED"
        if request.priority not in ApiRepairPriority:
            return "REPAIR_INVALID_REQUEST:INVALID_PRIORITY"
        if not request.circuit_domain:
            return "REPAIR_INVALID_REQUEST:CIRCUIT_DOMAIN_REQUIRED"
        return ""

    def submit(self, request: ApiRepairRequest) -> ApiRepairSubmitResult:
        invalid_reason = self._validate_request(request)
        if invalid_reason:
            self._rejected += 1
            return self._result(False, invalid_reason, request, self._circuit_for(request))
        if request.current_decision_wait_allowed:
            self._rejected += 1
            return self._result(False, "CURRENT_DECISION_REPAIR_WAIT_FORBIDDEN", request, self._circuit_for(request))
        circuit = self._circuit_for(request)
        # Dedupe/supersession is intentionally evaluated before circuit/rate-limit checks.
        # Duplicate repair requests must not consume broker/API repair budget or make
        # an open circuit look worse; they are queue-shaping events, not executions.
        if request.supersedes_key:
            old_key = self._supersession_index.get(request.supersedes_key)
            if old_key and old_key != request.dedupe_key:
                self._remove_by_dedupe_key(old_key)
                self._last_results.append({"accepted": False, "reason": "REPAIR_SUPERSEDED", "dedupe_key": old_key, "superseded_by": request.dedupe_key})
            self._supersession_index[request.supersedes_key] = request.dedupe_key
        if request.dedupe_key in self._dedupe:
            self._deduped += 1
            self._dedupe_counts[request.dedupe_key] += 1
            meta = self._dedupe_metadata[request.dedupe_key]
            meta.update({"last_duplicate_at_monotonic": time.monotonic(), "last_duplicate_request_id": request.request_id})
            return self._result(False, "REPAIR_DEDUPED", request, circuit)
        if not circuit.allow():
            self._rejected += 1
            self._circuit_open_reject_count += 1
            return self._result(False, "REPAIR_CIRCUIT_OPEN", request, circuit)
        if self.queue_size() >= self.capacity and not self._make_room_for(request.priority):
            self._rejected += 1
            return self._result(False, "REPAIR_QUEUE_FULL", request, circuit)
        self._queues[request.priority].append(request)
        self._dedupe.add(request.dedupe_key)
        self._dedupe_counts.setdefault(request.dedupe_key, 0)
        self._dedupe_metadata[request.dedupe_key].update({"first_request_id": request.request_id, "repair_kind": request.repair_kind})
        self._accepted += 1
        self._requests_by_domain[request.circuit_domain] += 1
        result = self._result(True, "ACCEPTED", request, circuit)
        self._last_results.append(result.to_dict())
        return result

    def next_request(self) -> Optional[ApiRepairRequest]:
        now = time.monotonic()
        for priority in ApiRepairPriority:
            queue = self._queues[priority]
            for _ in range(len(queue)):
                request = queue.popleft()
                if request.ready(now):
                    self._attempt_count += 1
                    return request
                queue.append(request)
        return None

    def next_batch(self, *, max_batch_size: int | None = None, compatible_only: bool = True) -> list[ApiRepairRequest]:
        max_batch_size = max(1, int(max_batch_size or self.max_batch_size))
        first = self.next_request()
        if first is None:
            self._last_batch_size = 0
            self._last_batch_wait_ms = 0.0
            return []
        batch = [first]
        if not compatible_only or first.priority in (ApiRepairPriority.P0_BROKER_ORDER_TRUTH,):
            self._micro_batch_flush_count += 1
            self._last_batch_size = len(batch)
            self._last_batch_wait_ms = 0.0
            return batch
        for priority in ApiRepairPriority:
            if priority != first.priority:
                continue
            queue = self._queues[priority]
            for _ in range(len(queue)):
                if len(batch) >= max_batch_size:
                    break
                candidate = queue.popleft()
                same_domain = candidate.circuit_domain == first.circuit_domain
                compatible = candidate.repair_kind == first.repair_kind and same_domain and candidate.ready()
                if compatible:
                    batch.append(candidate)
                    self._attempt_count += 1
                else:
                    queue.append(candidate)
            break
        self._micro_batch_flush_count += 1
        self._last_batch_size = len(batch)
        self._last_batch_wait_ms = self.default_batch_window_ms if len(batch) > 1 else 0.0
        return batch

    def begin_execution(self, request: ApiRepairRequest) -> ApiRepairSubmitResult:
        """Authorize repair execution immediately before a handler is invoked.

        Phase-6 rate limits/circuits are execution controls, not decision waits.
        A queued request can become temporarily non-executable after it was
        accepted; in that case the worker must not call the broker/API handler
        and must defer the request for a future background attempt.
        """
        circuit = self._circuit_for(request)
        if not circuit.allow():
            self._execution_deferred += 1
            self._execution_circuit_deferred += 1
            self._circuit_open_reject_count += 1
            delay = max(0.05, float(circuit.next_retry_at_monotonic or circuit.opened_until_monotonic or time.monotonic()) - time.monotonic())
            self.defer(request, reason="REPAIR_CIRCUIT_OPEN", delay_seconds=delay)
            return self._result(False, "REPAIR_CIRCUIT_OPEN", request, circuit)
        if not self._rate_limit_allows(request):
            self._rate_limited += 1
            self._execution_deferred += 1
            self._execution_rate_limit_deferred += 1
            self.defer(request, reason="REPAIR_RATE_LIMITED", delay_seconds=max(0.05, min(1.0, self.rate_limit_window_seconds)))
            return self._result(False, "REPAIR_RATE_LIMITED", request, circuit)
        return self._result(True, "EXECUTION_ALLOWED", request, circuit)

    def defer(self, request: ApiRepairRequest, *, reason: str, delay_seconds: float = 0.25) -> None:
        """Requeue a previously accepted request without creating duplicates."""
        deferred = replace(
            request,
            not_before_monotonic=max(time.monotonic() + max(0.01, float(delay_seconds or 0.01)), request.not_before_monotonic or 0.0),
        )
        self._queues[deferred.priority].append(deferred)
        self._dedupe.add(deferred.dedupe_key)
        self._last_results.append({
            "accepted": False,
            "reason": str(reason or "REPAIR_DEFERRED"),
            "dedupe_key": deferred.dedupe_key,
            "request_id": deferred.request_id,
            "current_decision_waited_for_repair": False,
        })

    def complete(self, request: ApiRepairRequest, *, latency_ms: float = 0.0, state_store_write_count: int = 0) -> None:
        self._completed += 1
        self._success_count += 1
        self._repair_output_state_store_write_count += max(0, int(state_store_write_count or 0))
        self._dedupe.discard(request.dedupe_key)
        for key, val in list(self._supersession_index.items()):
            if val == request.dedupe_key:
                self._supersession_index.pop(key, None)
        self._retry_used.pop(request.dedupe_key, None)
        self._circuit_for(request).mark_success(latency_ms)

    def fail(self, request: ApiRepairRequest, error: str = "") -> ApiRepairSubmitResult:
        self._failed += 1
        self._failure_count += 1
        error_text = str(error or "REPAIR_FAILED")
        if "TIMEOUT" in error_text.upper():
            self._timeouts += 1
        circuit = self._circuit_for(request)
        circuit.mark_failure(error_text, threshold=self.circuit_failure_threshold, cooldown_seconds=self.circuit_cooldown_seconds)
        self._dedupe.discard(request.dedupe_key)
        for key, val in list(self._supersession_index.items()):
            if val == request.dedupe_key:
                self._supersession_index.pop(key, None)
        used = self._retry_used.get(request.dedupe_key, 0) + 1
        self._retry_used[request.dedupe_key] = used
        if used <= int(request.retry_budget or 0) and circuit.allow():
            retry = replace(
                request,
                request_id=f"REP-{uuid.uuid4().hex[:12]}",
                created_monotonic=time.monotonic(),
                not_before_monotonic=max(time.monotonic(), request.not_before_monotonic or 0.0),
            )
            return self.submit(retry)
        self._rejected += 1
        self._retry_budget_exhausted_count += 1
        return self._result(False, "REPAIR_RETRY_BUDGET_EXHAUSTED", request, circuit)

    def queue_size(self) -> int:
        return sum(len(q) for q in self._queues.values())

    def metrics(self) -> Dict[str, Any]:
        now = time.monotonic()
        oldest = self._oldest_request()
        queue_by_priority = {priority.name: len(queue) for priority, queue in self._queues.items()}
        circuit_states = {domain: circuit.to_dict() for domain, circuit in self._circuits.items()}
        # Backward-compatible aliases for legacy tests/reports that used uppercase
        # logical domains before Phase-6 introduced circuit_domain.
        for alias, target in {
            "BROKER_TRUTH": "broker_order_truth",
            "QUOTE_DEPTH": "selected_leg_quote_depth",
            "OPTION_CHAIN": "option_chain_coverage",
            "MTF_BACKFILL": "historical_mtf_backfill",
            "DASHBOARD_REPORT": "dashboard_report_refresh",
        }.items():
            if target in circuit_states:
                circuit_states.setdefault(alias, circuit_states[target])
        return {
            "repair_queue_size": self.queue_size(),
            "repair_queue_capacity": self.capacity,
            "repair_queue_lag_ms": round((now - oldest.created_monotonic) * 1000.0, 3) if oldest else 0.0,
            "repair_queue_depth_by_priority": queue_by_priority,
            "repair_queue_by_priority": queue_by_priority,
            "repair_accepted": self._accepted,
            "repair_rejected": self._rejected,
            "repair_deduped": self._deduped,
            "repair_dedupe_count": self._deduped,
            "repair_dedupe_by_key": dict(self._dedupe_counts),
            "repair_dropped_low_priority": self._dropped_low_priority,
            "repair_completed": self._completed,
            "repair_failed": self._failed,
            "repair_attempt_count": self._attempt_count,
            "repair_success_count": self._success_count,
            "repair_failure_count": self._failure_count,
            "repair_timeout_count": self._timeouts,
            "repair_circuit_states": circuit_states,
            "repair_circuit_state_by_domain": circuit_states,
            "repair_circuit_open_count": sum(1 for c in self._circuits.values() if c.state == RepairCircuitState.OPEN),
            "repair_circuit_open_reject_count": self._circuit_open_reject_count,
            "repair_kind_contracts": {kind: {"priority": contract["priority"].name, "domain": contract["domain"], "circuit_domain": contract.get("circuit_domain"), "timeout_ms": contract["timeout_ms"]} for kind, contract in REPAIR_KIND_CONTRACTS.items()},
            "repair_retry_used": dict(self._retry_used),
            "repair_requests_by_domain": dict(self._requests_by_domain),
            "retry_budget_exhausted_count": self._retry_budget_exhausted_count,
            "rate_limit_block_count": self._rate_limited,
            "repair_execution_deferred_count": self._execution_deferred,
            "repair_execution_circuit_deferred_count": self._execution_circuit_deferred,
            "repair_execution_rate_limit_deferred_count": self._execution_rate_limit_deferred,
            "micro_batch_flush_count": self._micro_batch_flush_count,
            "repair_batch_size": self._last_batch_size,
            "repair_batch_wait_ms": self._last_batch_wait_ms,
            "repair_output_state_store_write_count": self._repair_output_state_store_write_count,
            "repair_output_rejected_count": self._repair_output_rejected_count,
            "repair_current_decision_wait_ms": 0.0,
            "scan_time_repair_wait_ms": 0.0,
            "current_decision_waits_for_repair": False,
            "current_decision_waited_for_repair": False,
            "phase6_scheduler_only_rest_repair_owner": True,
            "phase6_no_retry_storm_guard": True,
        }

    def health_snapshot(self) -> Dict[str, Any]:
        metrics = self.metrics()
        oldest = self._oldest_request()
        return {
            "status": "OK" if metrics.get("repair_circuit_open_count", 0) == 0 else "DEGRADED",
            "queue_depth_by_priority": metrics["repair_queue_depth_by_priority"],
            "oldest_request_age_ms": metrics["repair_queue_lag_ms"] if oldest else 0.0,
            "circuit_state_by_domain": metrics["repair_circuit_state_by_domain"],
            "dedupe_count": metrics["repair_dedupe_count"],
            "batch_size": metrics["repair_batch_size"],
            "batch_wait_ms": metrics["repair_batch_wait_ms"],
            "retry_budget_exhausted_count": metrics["retry_budget_exhausted_count"],
            "top_repair_reasons": [item.get("reason") for item in list(self._last_results)[-10:]],
            "p0_p1_health_summary": self._p0_p1_health_summary(metrics),
            "current_decision_waited_for_repair": False,
        }

    def record_output_rejected(self) -> None:
        self._repair_output_rejected_count += 1

    def _remove_by_dedupe_key(self, dedupe_key: str) -> bool:
        removed = False
        for queue in self._queues.values():
            kept = deque()
            while queue:
                item = queue.popleft()
                if item.dedupe_key == dedupe_key:
                    removed = True
                    self._dedupe.discard(dedupe_key)
                    continue
                kept.append(item)
            queue.extend(kept)
        if removed:
            self._dedupe.discard(dedupe_key)
            self._retry_used.pop(dedupe_key, None)
            for key, val in list(self._supersession_index.items()):
                if val == dedupe_key:
                    self._supersession_index.pop(key, None)
        return removed

    def _p0_p1_health_summary(self, metrics: Mapping[str, Any]) -> str:
        p0 = metrics.get("repair_queue_depth_by_priority", {}).get(ApiRepairPriority.P0_BROKER_ORDER_TRUTH.name, 0)
        p1 = metrics.get("repair_queue_depth_by_priority", {}).get(ApiRepairPriority.P1_SELECTED_LEG_QUOTE_DEPTH.name, 0)
        open_circuits = [d for d, c in metrics.get("repair_circuit_state_by_domain", {}).items() if c.get("state") == RepairCircuitState.OPEN]
        if open_circuits:
            return "DEGRADED_OPEN_CIRCUITS:" + ",".join(open_circuits)
        if p0 or p1:
            return f"REPAIR_PENDING:P0={p0},P1={p1}"
        return "P0_P1_HEALTHY"

    def _rate_limit_allows(self, request: ApiRepairRequest) -> bool:
        now = time.monotonic()
        q = self._domain_attempts[request.circuit_domain]
        while q and now - q[0] > self.rate_limit_window_seconds:
            q.popleft()
        if len(q) >= self.per_domain_rate_limit:
            return False
        q.append(now)
        return True

    def _circuit_for(self, request: ApiRepairRequest) -> CircuitState:
        domain = str(request.circuit_domain or request.domain or "unknown").lower()
        return self._circuits.setdefault(domain, CircuitState())

    def _make_room_for(self, incoming_priority: ApiRepairPriority) -> bool:
        for priority in sorted(ApiRepairPriority, reverse=True):
            if int(priority) <= int(incoming_priority):
                continue
            queue = self._queues[priority]
            if queue:
                dropped = queue.pop()
                self._dedupe.discard(dropped.dedupe_key)
                for key, val in list(self._supersession_index.items()):
                    if val == dropped.dedupe_key:
                        self._supersession_index.pop(key, None)
                self._dropped_low_priority += 1
                return True
        return False

    def _oldest_request(self) -> Optional[ApiRepairRequest]:
        oldest: Optional[ApiRepairRequest] = None
        for queue in self._queues.values():
            for item in queue:
                if oldest is None or item.created_monotonic < oldest.created_monotonic:
                    oldest = item
        return oldest

    def _result(self, accepted: bool, reason: str, request: ApiRepairRequest, circuit: CircuitState) -> ApiRepairSubmitResult:
        oldest = self._oldest_request()
        lag_ms = round((time.monotonic() - oldest.created_monotonic) * 1000.0, 3) if oldest else 0.0
        result = ApiRepairSubmitResult(
            accepted=accepted,
            reason=reason,
            dedupe_key=request.dedupe_key,
            request_id=request.request_id if accepted else "",
            priority=request.priority.name,
            queue_size=self.queue_size(),
            queue_capacity=self.capacity,
            circuit_state=circuit.state,
            queue_lag_ms=lag_ms,
            repair_queued=bool(accepted),
            current_decision_waited_for_repair=False,
            current_decision_waits_for_repair=False,
            circuit_domain=request.circuit_domain,
            domain=request.domain,
            retry_budget=int(request.retry_budget or 0),
            dedupe_count=int(self._dedupe_counts.get(request.dedupe_key, 0)),
        )
        self._last_results.append(result.to_dict())
        return result
