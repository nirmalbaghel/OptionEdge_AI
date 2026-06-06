from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

from optionedge_ai.data_truth.models import DataTruthCheck, LegTruthSnapshot
from optionedge_ai.data_truth.quote_freshness_validator import QuoteFreshnessValidator


class WebSocketBrokerCrossValidator:
    """Cross-validates Kite REST/broker quote with optional WebSocket tick cache.

    If a websocket feed is attached to the broker, it is always enforced. If no
    feed exists, `data_truth.require_websocket_for_execution` decides whether to
    fail closed or run in REST-only mode. This keeps PAPER and LIVE behavior the
    same while allowing staged deployment on systems that have not started the
    websocket service yet.
    """

    def __init__(self, settings: Any = None):
        self.settings = settings
        self.require_websocket = bool(self._get("data_truth.require_websocket_for_execution", False))
        self.max_age_seconds = float(self._get("data_truth.max_websocket_age_seconds", self._get("risk.stale_feed_seconds", 5)))
        self.max_mismatch_pct = float(self._get("data_truth.max_broker_websocket_mismatch_pct", 2.0))
        self.freshness = QuoteFreshnessValidator(self.max_age_seconds)

    def evaluate(self, broker: Any = None, legs: Iterable[Any] = ()) -> DataTruthCheck:
        reasons: List[str] = []
        diagnostics: Dict[str, Any] = {"feed_present": False, "legs": []}
        feed = getattr(broker, "websocket_feed", None) or getattr(broker, "ws_feed", None) or getattr(broker, "ticker_feed", None) if broker is not None else None
        if feed is None:
            if self.require_websocket:
                reasons.append("WEBSOCKET_FEED_NOT_AVAILABLE")
            else:
                return DataTruthCheck("websocket_broker_cross_validator", True, "PASS", "INFO", 82.0, "REST quote mode approved; websocket feed not configured", {"feed_present": False, "require_websocket": False})
        else:
            diagnostics["feed_present"] = True
            health = getattr(feed, "health", None)
            connected = bool(getattr(health, "connected", False)) if health is not None else True
            age = float(getattr(health, "age_seconds", 0.0)) if health is not None else 0.0
            diagnostics["connected"] = connected
            diagnostics["age_seconds"] = age
            if not connected:
                reasons.append(f"WEBSOCKET_DISCONNECTED:{getattr(health, 'error', '')}")
            if age > self.max_age_seconds:
                reasons.append(f"WEBSOCKET_STALE:{age:.2f}s>{self.max_age_seconds:.2f}s")
            for leg in legs or []:
                token = getattr(leg, "instrument_token", None)
                label = getattr(leg, "tradingsymbol", None) or getattr(leg, "symbol_hint", "UNKNOWN")
                tick = None
                if token and hasattr(feed, "get_tick"):
                    try:
                        tick = feed.get_tick(int(token))
                    except Exception as exc:
                        reasons.append(f"WEBSOCKET_TICK_READ_FAILED:{label}:{exc!r}")
                if not tick:
                    reasons.append(f"WEBSOCKET_TICK_MISSING:{label}")
                    diagnostics["legs"].append({"label": label, "instrument_token": token, "tick_present": False})
                    continue
                ws_ltp = self._num(tick.get("last_price") or tick.get("ltp"))
                broker_ltp = self._num(getattr(leg, "price", 0.0))
                ts = tick.get("_received_at") or tick.get("timestamp") or tick.get("last_trade_time")
                fresh = self.freshness.evaluate(ts, label=str(label))
                mismatch = abs(ws_ltp - broker_ltp) / max(1.0, (ws_ltp + broker_ltp) / 2) * 100.0 if ws_ltp > 0 and broker_ltp > 0 else 0.0
                diagnostics["legs"].append({"label": label, "instrument_token": token, "tick_present": True, "ws_ltp": ws_ltp, "broker_ltp": broker_ltp, "mismatch_pct": round(mismatch, 4), "tick_age_seconds": fresh.age_seconds})
                if ws_ltp <= 0:
                    reasons.append(f"WEBSOCKET_LTP_MISSING:{label}")
                if not fresh.approved:
                    reasons.append(fresh.reason)
                if mismatch > self.max_mismatch_pct:
                    reasons.append(f"BROKER_WEBSOCKET_LTP_MISMATCH:{label}:{mismatch:.2f}%>{self.max_mismatch_pct:.2f}%")
        approved = not reasons
        score = 100.0 if approved else max(0.0, 100.0 - len(reasons) * 20.0)
        return DataTruthCheck("websocket_broker_cross_validator", approved, "PASS" if approved else "BLOCK", "INFO" if approved else "BLOCK", round(score, 2), "Broker/WebSocket cross-check approved" if approved else "; ".join(reasons[:5]), diagnostics | {"reasons": reasons})

    @staticmethod
    def _num(value: Any) -> float:
        try:
            return float(value or 0.0)
        except Exception:
            return 0.0

    def _get(self, key: str, default: Any = None) -> Any:
        return getattr(self.settings, "get", lambda k, d=None: d)(key, default)
