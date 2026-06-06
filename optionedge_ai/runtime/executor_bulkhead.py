from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import asdict, dataclass
from typing import Any, Callable
import threading
import time


class BulkheadRejectedError(RuntimeError):
    pass


@dataclass(frozen=True)
class BulkheadSubmitResult:
    name: str
    accepted: bool
    reason: str
    inflight: int
    max_inflight: int
    queue_lag_ms: float
    submit_elapsed_ms: float
    executor_kind: str = "THREAD"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ExecutorBulkhead:
    """Bounded executor wrapper for warm/cold-path work.

    It prevents slow side-effect domains from growing unbounded in-flight work.
    The decision hot path should use `submit(..., block=False)` or call through
    orchestrator helpers that ignore rejected cold-path jobs safely.
    """

    def __init__(
        self,
        *,
        name: str,
        max_workers: int = 1,
        max_inflight: int | None = None,
        thread_name_prefix: str = "",
        executor_kind: str = "THREAD",
    ) -> None:
        self.name = str(name or "executor_bulkhead")
        self.executor_kind = str(executor_kind or "THREAD").upper()
        self.max_workers = max(1, int(max_workers or 1))
        self.max_inflight = max(self.max_workers, int(max_inflight or self.max_workers))
        self._executor = ThreadPoolExecutor(max_workers=self.max_workers, thread_name_prefix=thread_name_prefix or self.name)
        self._semaphore = threading.BoundedSemaphore(self.max_inflight)
        self._lock = threading.RLock()
        self._inflight = 0
        self._accepted = 0
        self._rejected = 0
        self._completed = 0
        self._failed = 0
        self._last_queue_lag_ms = 0.0
        self._last_submit_result = BulkheadSubmitResult(
            name=self.name,
            accepted=True,
            reason="INITIALIZED",
            inflight=0,
            max_inflight=self.max_inflight,
            queue_lag_ms=0.0,
            submit_elapsed_ms=0.0,
            executor_kind=self.executor_kind,
        )

    def submit(self, fn: Callable[..., Any], /, *args: Any, block: bool = False, timeout: float | None = None, **kwargs: Any) -> Future:
        started = time.perf_counter()
        acquired = self._semaphore.acquire(blocking=bool(block), timeout=max(0.0, float(timeout or 0.0)) if block else None)
        if not acquired:
            future: Future = Future()
            with self._lock:
                self._rejected += 1
                self._last_submit_result = self._result(False, "BULKHEAD_FULL", started)
            future.set_exception(BulkheadRejectedError(f"BULKHEAD_FULL:{self.name}"))
            return future
        queued_at = time.monotonic()
        with self._lock:
            self._accepted += 1
            self._inflight += 1
            self._last_submit_result = self._result(True, "ACCEPTED", started)

        def _wrapped() -> Any:
            with self._lock:
                self._last_queue_lag_ms = round(max(0.0, (time.monotonic() - queued_at) * 1000.0), 3)
            try:
                result = fn(*args, **kwargs)
                with self._lock:
                    self._completed += 1
                return result
            except Exception:
                with self._lock:
                    self._failed += 1
                raise
            finally:
                with self._lock:
                    self._inflight = max(0, self._inflight - 1)
                self._semaphore.release()

        return self._executor.submit(_wrapped)

    def last_submit_result(self) -> BulkheadSubmitResult:
        with self._lock:
            return self._last_submit_result

    def metrics(self) -> dict[str, Any]:
        with self._lock:
            prefix = self.name
            return {
                f"{prefix}_bulkhead_schema_version": "executor_bulkhead.v1",
                f"{prefix}_executor_kind": self.executor_kind,
                f"{prefix}_max_workers": self.max_workers,
                f"{prefix}_max_inflight": self.max_inflight,
                f"{prefix}_inflight": self._inflight,
                f"{prefix}_accepted": self._accepted,
                f"{prefix}_rejected": self._rejected,
                f"{prefix}_completed": self._completed,
                f"{prefix}_failed": self._failed,
                f"{prefix}_queue_lag_ms": self._last_queue_lag_ms,
                f"{prefix}_hot_path_blocks": False,
            }

    def shutdown(self, wait: bool = True, cancel_futures: bool = False) -> None:
        self._executor.shutdown(wait=wait, cancel_futures=cancel_futures)

    def _result(self, accepted: bool, reason: str, started: float) -> BulkheadSubmitResult:
        return BulkheadSubmitResult(
            name=self.name,
            accepted=accepted,
            reason=reason,
            inflight=self._inflight,
            max_inflight=self.max_inflight,
            queue_lag_ms=self._last_queue_lag_ms,
            submit_elapsed_ms=round((time.perf_counter() - started) * 1000.0, 3),
            executor_kind=self.executor_kind,
        )
