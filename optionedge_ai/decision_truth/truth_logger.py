from __future__ import annotations

import atexit
import json
import queue
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Tuple


class DecisionTruthLogger:
    """Compact JSONL decision-truth logger with a non-blocking queue.

    Phase 1A must not slow or change the decision path, so normal truth rows are
    queued and written by a daemon worker.  If the queue is full, the row is
    dropped with an in-memory counter rather than blocking market scanning.
    """

    def __init__(self, base_path: str = "data/logs/decision_truth", *, enabled: bool = True, queue_maxsize: int = 50000) -> None:
        self.base = Path(base_path)
        self.enabled = bool(enabled)
        self.queue_maxsize = max(100, int(queue_maxsize or 50000))
        self._queue: queue.Queue[Dict[str, Any]] | None = None
        self._worker: threading.Thread | None = None
        self._stop = threading.Event()
        self.enqueued = 0
        self.written = 0
        self.dropped = 0
        if self.enabled:
            self._start()
            atexit.register(self.shutdown)

    def log_async(self, record: Dict[str, Any]) -> str:
        if not self.enabled:
            return "DISABLED"
        if self._queue is None:
            self._start()
        payload = dict(record or {})
        payload.setdefault("logged_at", datetime.now().isoformat())
        try:
            self._queue.put_nowait(payload)  # type: ignore[union-attr]
            self.enqueued += 1
            return "QUEUED_ASYNC"
        except queue.Full:
            self.dropped += 1
            return "QUEUE_FULL_DROPPED"

    def metrics(self) -> Dict[str, int | bool]:
        return {"enabled": self.enabled, "enqueued": self.enqueued, "written": self.written, "dropped": self.dropped}

    def shutdown(self) -> None:
        if not self.enabled:
            return
        self._stop.set()
        if self._worker is not None and self._worker.is_alive():
            self._worker.join(timeout=2.0)
        self._drain(max_items=100000, wait_seconds=0.0)

    def _start(self) -> None:
        if self._worker is not None:
            return
        self._queue = queue.Queue(maxsize=self.queue_maxsize)
        self._worker = threading.Thread(target=self._loop, name="DecisionTruthLogger", daemon=True)
        self._worker.start()

    def _loop(self) -> None:
        while not self._stop.is_set():
            self._drain(max_items=250, wait_seconds=0.25)
        self._drain(max_items=100000, wait_seconds=0.0)

    def _drain(self, max_items: int, wait_seconds: float) -> None:
        if self._queue is None:
            return
        items = []
        try:
            items.append(self._queue.get(timeout=max(0.0, wait_seconds)))
        except queue.Empty:
            return
        for _ in range(max(0, max_items - 1)):
            try:
                items.append(self._queue.get_nowait())
            except queue.Empty:
                break
        if not items:
            return
        self.base.mkdir(parents=True, exist_ok=True)
        path = self.base / f"decision_truth_{datetime.now().date().isoformat()}.jsonl"
        try:
            with path.open("a", encoding="utf-8") as fh:
                for item in items:
                    fh.write(json.dumps(item, default=str, ensure_ascii=False) + "\n")
                    self.written += 1
        except Exception:
            self.dropped += len(items)
