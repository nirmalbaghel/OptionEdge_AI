from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional

from optionedge_ai.data.subscription_planner import SubscriptionPlanner
from optionedge_ai.state_store.live_data_contracts import MarketDataSourceType, QuoteStateStore


@dataclass
class WebSocketHealth:
    connected: bool = False
    last_tick_at: Optional[datetime] = None
    subscribed_tokens: List[int] = field(default_factory=list)
    full_mode_tokens: List[int] = field(default_factory=list)
    quote_mode_tokens: List[int] = field(default_factory=list)
    ltp_mode_tokens: List[int] = field(default_factory=list)
    subscription_plan: Dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None

    @property
    def age_seconds(self) -> float:
        if not self.last_tick_at:
            return 999999.0
        return max(0.0, (datetime.now() - self.last_tick_at).total_seconds())


class KiteWebSocketFeed:
    """Optional real KiteTicker live feed cache.

    The single-cycle --once command can use Kite REST quotes, but long-running
    paper/shadow/live sessions should start this feed and consume tick cache.
    No synthetic ticks are generated here.
    """

    def __init__(
        self,
        api_key: str,
        access_token: str,
        max_stale_seconds: float = 5.0,
        *,
        max_full_depth_tokens: int = 200,
        max_total_tokens: int = 3000,
        quote_state_store: QuoteStateStore | None = None,
    ) -> None:
        self.api_key = api_key
        self.access_token = access_token
        self.max_stale_seconds = max_stale_seconds
        self.subscription_planner = SubscriptionPlanner(
            max_full_depth_tokens=max_full_depth_tokens,
            max_total_tokens=max_total_tokens,
        )
        self._ticker: Any = None
        self._lock = threading.RLock()
        self._ticks: Dict[int, Dict[str, Any]] = {}
        self.health = WebSocketHealth()
        self.quote_state_store = quote_state_store

    def start(self, instrument_tokens: Iterable[int], threaded: bool = True) -> None:
        plan = self.subscription_planner.build(instrument_tokens)
        tokens = list(plan.subscribed_tokens)
        if not tokens:
            raise ValueError("KiteWebSocketFeed requires at least one valid instrument token")
        try:
            from kiteconnect import KiteTicker  # type: ignore
        except Exception as exc:
            raise RuntimeError("kiteconnect package is required for live WebSocket feed") from exc
        self._ticker = KiteTicker(self.api_key, self.access_token)
        self.health.subscribed_tokens = tokens
        self.health.full_mode_tokens = list(plan.full_tokens)
        self.health.quote_mode_tokens = list(plan.quote_tokens)
        self.health.ltp_mode_tokens = list(plan.ltp_tokens)
        self.health.subscription_plan = plan.to_dict()

        def on_ticks(ws: Any, ticks: List[Dict[str, Any]]) -> None:
            now = datetime.now()
            with self._lock:
                for tick in ticks:
                    token = int(tick.get("instrument_token") or 0)
                    if token:
                        tick["_received_at"] = now
                        self._ticks[token] = tick
                if self.quote_state_store is not None:
                    self.quote_state_store.publish_many(
                        ticks,
                        source_type=MarketDataSourceType.WEBSOCKET,
                    )
                self.health.connected = True
                self.health.last_tick_at = now
                self.health.error = None

        def on_connect(ws: Any, response: Any) -> None:
            ws.subscribe(tokens)
            if plan.full_tokens:
                ws.set_mode(ws.MODE_FULL, list(plan.full_tokens))
            if plan.quote_tokens and hasattr(ws, "MODE_QUOTE"):
                ws.set_mode(ws.MODE_QUOTE, list(plan.quote_tokens))
            if plan.ltp_tokens and hasattr(ws, "MODE_LTP"):
                ws.set_mode(ws.MODE_LTP, list(plan.ltp_tokens))
            self.health.connected = True

        def on_close(ws: Any, code: Any, reason: Any) -> None:
            self.health.connected = False
            self.health.error = f"closed: {code} {reason}"

        def on_error(ws: Any, code: Any, reason: Any) -> None:
            self.health.error = f"error: {code} {reason}"

        self._ticker.on_ticks = on_ticks
        self._ticker.on_connect = on_connect
        self._ticker.on_close = on_close
        self._ticker.on_error = on_error
        self._ticker.connect(threaded=threaded)
        if threaded:
            time.sleep(0.5)

    def get_tick(self, instrument_token: int) -> Optional[Dict[str, Any]]:
        with self._lock:
            return dict(self._ticks.get(int(instrument_token), {})) or None

    def all_ticks(self) -> Dict[int, Dict[str, Any]]:
        with self._lock:
            return {k: dict(v) for k, v in self._ticks.items()}

    def assert_healthy(self) -> None:
        if not self.health.connected:
            raise RuntimeError(f"Kite WebSocket not connected: {self.health.error}")
        if self.health.age_seconds > self.max_stale_seconds:
            raise RuntimeError(f"Kite WebSocket stale: {self.health.age_seconds:.2f}s")
