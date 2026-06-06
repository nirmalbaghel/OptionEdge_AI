from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any, Iterable, Mapping
import threading
import time

from optionedge_ai.state_store import MarketDataSourceType, QuoteStateStore


@dataclass(frozen=True)
class MarketDataIngestionMetrics:
    schema_version: str
    quote_state_update_count: int
    last_update_at: str
    last_source: str
    last_error: str
    websocket_tick_batches: int
    websocket_tick_count: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class MarketDataIngestionService:
    """Single-writer facade for WebSocket-first quote/depth/OI state.

    This service deliberately performs no strategy evaluation, no REST repair,
    and no broker order work.  It accepts already-received market data events
    (normally from KiteWebSocketFeed.on_ticks) and publishes immutable quote
    records into QuoteStateStore.
    """

    def __init__(self, quote_state_store: QuoteStateStore | None = None) -> None:
        self.quote_state_store = quote_state_store or QuoteStateStore()
        self._lock = threading.RLock()
        self._last_update_at = ""
        self._last_source = "NONE"
        self._last_error = ""
        self._websocket_tick_batches = 0
        self._websocket_tick_count = 0

    def ingest_websocket_ticks(self, ticks: Iterable[Mapping[str, Any]]) -> tuple[Any, ...]:
        started = time.perf_counter()
        rows = [dict(t or {}) for t in (ticks or [])]
        try:
            published = self.quote_state_store.publish_many(rows, source_type=MarketDataSourceType.WEBSOCKET)
            with self._lock:
                self._last_update_at = datetime.now().isoformat(timespec="milliseconds")
                self._last_source = MarketDataSourceType.WEBSOCKET.value
                self._last_error = ""
                self._websocket_tick_batches += 1
                self._websocket_tick_count += len(rows)
                self._last_ingest_ms = round((time.perf_counter() - started) * 1000.0, 3)
            return published
        except Exception as exc:
            with self._lock:
                self._last_error = repr(exc)
                self._last_update_at = datetime.now().isoformat(timespec="milliseconds")
            raise

    def metrics(self) -> dict[str, Any]:
        store_metrics = self.quote_state_store.metrics()
        with self._lock:
            base = MarketDataIngestionMetrics(
                schema_version="market_data_ingestion_service.v1",
                quote_state_update_count=int(store_metrics.get("quote_state_update_count", 0) or 0),
                last_update_at=self._last_update_at,
                last_source=self._last_source,
                last_error=self._last_error,
                websocket_tick_batches=self._websocket_tick_batches,
                websocket_tick_count=self._websocket_tick_count,
            ).to_dict()
        base.update({f"quote_store_{k}": v for k, v in store_metrics.items()})
        base["trade_hot_path"] = False
        base["current_decision_waited_for_quote_repair"] = False
        return base
