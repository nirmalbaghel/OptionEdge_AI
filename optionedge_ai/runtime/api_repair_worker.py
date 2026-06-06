from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Dict, Mapping
import time

from .api_repair_scheduler import ApiRepairRequest, ApiRepairScheduler, _redact_mapping, _redact_text


ApiRepairHandler = Callable[[ApiRepairRequest], Mapping[str, Any] | Any]
ApiRepairStateWriter = Callable[[ApiRepairRequest, Mapping[str, Any]], int | bool | None]


@dataclass(frozen=True)
class ApiRepairExecutionResult:
    request_id: str
    dedupe_key: str
    repair_kind: str
    domain: str
    priority: str
    status: str
    reason: str
    elapsed_ms: float
    timeout_ms: int
    current_decision_waits_for_repair: bool = False
    trade_hot_path: bool = False
    handler_result: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        out = asdict(self)
        out["handler_result"] = dict(self.handler_result or {})
        return out


class ApiRepairWorker:
    """Executes scheduler-owned repair work outside the decision hot path."""

    def __init__(self, scheduler: ApiRepairScheduler, *, handlers: Mapping[str, ApiRepairHandler] | None = None, state_writers: Mapping[str, ApiRepairStateWriter] | None = None) -> None:
        self.scheduler = scheduler
        self.handlers: Dict[str, ApiRepairHandler] = {str(k).upper(): v for k, v in dict(handlers or {}).items()}
        self.state_writers: Dict[str, ApiRepairStateWriter] = {str(k).upper(): v for k, v in dict(state_writers or {}).items()}
        self._processed = 0
        self._succeeded = 0
        self._failed = 0
        self._no_handler = 0

    def register_handler(self, repair_kind: str, handler: ApiRepairHandler) -> None:
        self.handlers[str(repair_kind or "").upper()] = handler

    def register_state_writer(self, domain: str, writer: ApiRepairStateWriter) -> None:
        self.state_writers[str(domain or "").upper()] = writer

    def process_next(self) -> ApiRepairExecutionResult | None:
        request = self.scheduler.next_request()
        if request is None:
            return None
        return self._execute(request)

    def drain(self, *, max_requests: int = 10, max_elapsed_ms: float = 250.0) -> list[ApiRepairExecutionResult]:
        started = time.perf_counter()
        out: list[ApiRepairExecutionResult] = []
        max_requests = max(1, int(max_requests or 1))
        max_elapsed_ms = max(1.0, float(max_elapsed_ms or 1.0))
        while len(out) < max_requests:
            if (time.perf_counter() - started) * 1000.0 >= max_elapsed_ms:
                break
            result = self.process_next()
            if result is None:
                break
            out.append(result)
        return out


    def drain_batches(self, *, max_batches: int = 5, max_batch_size: int = 25) -> list[list[ApiRepairExecutionResult]]:
        """Drain compatible micro-batches outside the decision hot path."""
        batches: list[list[ApiRepairExecutionResult]] = []
        for _ in range(max(1, int(max_batches or 1))):
            requests = self.scheduler.next_batch(max_batch_size=max_batch_size)
            if not requests:
                break
            batches.append([self._execute(request) for request in requests])
        return batches

    def metrics(self) -> dict[str, Any]:
        return {
            "repair_worker_processed": self._processed,
            "repair_worker_succeeded": self._succeeded,
            "repair_worker_failed": self._failed,
            "repair_worker_no_handler": self._no_handler,
            "current_decision_waits_for_repair": False,
            "trade_hot_path": False,
        }

    def _execute(self, request: ApiRepairRequest) -> ApiRepairExecutionResult:
        started = time.perf_counter()
        self._processed += 1
        execution_gate = self.scheduler.begin_execution(request)
        if not execution_gate.accepted:
            return self._result(request, "DEFERRED", execution_gate.reason, started, execution_gate.to_dict())
        kind = str(request.repair_kind or "").upper()
        handler = self.handlers.get(kind)
        if handler is None:
            self._no_handler += 1
            self.scheduler.fail(request, "NO_REPAIR_HANDLER_REGISTERED")
            return self._result(request, "NO_HANDLER", "NO_REPAIR_HANDLER_REGISTERED", started, {})
        try:
            raw = handler(request)
            payload = dict(raw) if isinstance(raw, Mapping) else {"result": raw}
            write_count = self._apply_state_writer(request, payload)
            if write_count is None:
                self._failed += 1
                self.scheduler.record_output_rejected()
                return self._result(request, "REJECTED", "REPAIR_OUTPUT_REJECTED:APPROVED_STATE_WRITER_REQUIRED", started, _redact_mapping(payload))
            elapsed_ms = (time.perf_counter() - started) * 1000.0
            if elapsed_ms > int(request.timeout_ms):
                self._failed += 1
                retry_result = self.scheduler.fail(request, "REPAIR_TIMEOUT_EXCEEDED")
                return self._result(
                    request,
                    "TIMEOUT",
                    retry_result.reason or "REPAIR_TIMEOUT_EXCEEDED",
                    started,
                    {"elapsed_ms": round(elapsed_ms, 3), "retry_result": retry_result.to_dict()},
                )
            self.scheduler.complete(request, latency_ms=elapsed_ms, state_store_write_count=int(write_count or 0))
            self._succeeded += 1
            return self._result(request, "SUCCESS", "REPAIR_COMPLETED", started, _redact_mapping(payload))
        except Exception as exc:
            self._failed += 1
            retry_result = self.scheduler.fail(request, _redact_text(repr(exc)))
            return self._result(
                request,
                "FAILED",
                retry_result.reason or f"REPAIR_FAILED:{exc!r}",
                started,
                {"exception_class": exc.__class__.__name__, "exception": _redact_text(repr(exc)), "retry_result": retry_result.to_dict()},
            )

    def _apply_state_writer(self, request: ApiRepairRequest, payload: Mapping[str, Any]) -> int | None:
        """Apply repair output through an approved writer path when requested.

        Handler-returned market/broker data must not be treated as store truth just
        because a handler executed. If a handler declares `requires_state_store_write`,
        Phase 6 requires an approved writer for the request domain/repair kind.
        """
        explicit_count = int(payload.get("state_store_write_count", 0) or 0)
        requires_write = bool(
            payload.get("requires_state_store_write")
            or payload.get("state_store_payload") is not None
            or explicit_count > 0
        )
        if not requires_write:
            return 0
        writer = self.state_writers.get(str(request.domain or "").upper()) or self.state_writers.get(str(request.repair_kind or "").upper())
        if writer is None:
            return None
        written = writer(request, payload)
        if isinstance(written, bool):
            return 1 if written else 0
        return int(written or 0)

    def _result(
        self,
        request: ApiRepairRequest,
        status: str,
        reason: str,
        started: float,
        payload: Mapping[str, Any],
    ) -> ApiRepairExecutionResult:
        return ApiRepairExecutionResult(
            request_id=request.request_id,
            dedupe_key=request.dedupe_key,
            repair_kind=request.repair_kind,
            domain=request.domain,
            priority=request.priority.name,
            status=status,
            reason=reason,
            elapsed_ms=round((time.perf_counter() - started) * 1000.0, 3),
            timeout_ms=int(request.timeout_ms),
            handler_result=dict(payload or {}),
        )
