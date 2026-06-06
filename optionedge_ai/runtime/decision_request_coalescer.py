from __future__ import annotations

import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Mapping


@dataclass(frozen=True)
class DecisionRequestToken:
    symbol: str
    sequence: int
    request_id: str
    cycle_id: str = ""
    created_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="milliseconds"))
    created_monotonic: float = field(default_factory=time.monotonic)
    supersedes_request_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class DecisionRequestStatus:
    current: bool
    reason: str
    symbol: str
    sequence: int
    request_id: str
    latest_sequence: int
    latest_request_id: str
    diagnostic_only: bool
    trade_eligible: bool
    schema_version: str = "decision_request_coalescer.v1"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class DecisionRequestCoalescer:
    """Coalesce same-symbol decision requests and supersede stale in-flight work.

    The object is memory-only and broker-independent.  It does not cancel Python
    work that is already running; instead it gives the pipeline a deterministic
    token check so an older result cannot become PAPER/LIVE executable after a
    newer same-symbol request has started.
    """

    def __init__(self, *, max_completed: int = 256) -> None:
        self.max_completed = max(1, int(max_completed or 256))
        self._lock = threading.RLock()
        self._latest_by_symbol: dict[str, DecisionRequestToken] = {}
        self._sequence_by_symbol: dict[str, int] = {}
        self._completed: list[dict[str, Any]] = []
        self._claim_count = 0
        self._superseded_count = 0

    def claim(self, symbol: str, *, cycle_id: str = "") -> DecisionRequestToken:
        key = self._key(symbol)
        with self._lock:
            previous = self._latest_by_symbol.get(key)
            sequence = int(self._sequence_by_symbol.get(key, 0)) + 1
            self._sequence_by_symbol[key] = sequence
            token = DecisionRequestToken(
                symbol=key,
                sequence=sequence,
                request_id=f"DRQ-{key}-{uuid.uuid4().hex[:10]}",
                cycle_id=str(cycle_id or ""),
                supersedes_request_id=previous.request_id if previous else "",
            )
            self._latest_by_symbol[key] = token
            self._claim_count += 1
            if previous is not None:
                self._superseded_count += 1
            return token

    def status(self, token: DecisionRequestToken | Mapping[str, Any]) -> DecisionRequestStatus:
        symbol = self._key(token.symbol if isinstance(token, DecisionRequestToken) else token.get("symbol", "UNKNOWN"))
        sequence = int(token.sequence if isinstance(token, DecisionRequestToken) else token.get("sequence", 0) or 0)
        request_id = str(token.request_id if isinstance(token, DecisionRequestToken) else token.get("request_id", ""))
        with self._lock:
            latest = self._latest_by_symbol.get(symbol)
            current = latest is not None and latest.sequence == sequence and latest.request_id == request_id
            return DecisionRequestStatus(
                current=current,
                reason="CURRENT_DECISION_REQUEST" if current else "SUPERSEDED_DECISION_REQUEST",
                symbol=symbol,
                sequence=sequence,
                request_id=request_id,
                latest_sequence=int(latest.sequence if latest else 0),
                latest_request_id=str(latest.request_id if latest else ""),
                diagnostic_only=not current,
                trade_eligible=current,
            )

    def complete(self, token: DecisionRequestToken | Mapping[str, Any], *, decision_id: str = "", status: str = "") -> DecisionRequestStatus:
        request_status = self.status(token)
        record = {
            "timestamp": datetime.now().isoformat(timespec="milliseconds"),
            "decision_id": decision_id,
            "status": status,
            **request_status.to_dict(),
        }
        symbol = request_status.symbol
        request_id = request_status.request_id
        with self._lock:
            latest = self._latest_by_symbol.get(symbol)
            if latest is not None and latest.request_id == request_id:
                self._latest_by_symbol.pop(symbol, None)
            self._completed.append(record)
            if len(self._completed) > self.max_completed:
                self._completed = self._completed[-self.max_completed :]
        return request_status

    def metrics(self) -> dict[str, Any]:
        with self._lock:
            return {
                "decision_request_claim_count": self._claim_count,
                "decision_request_superseded_count": self._superseded_count,
                "decision_request_active_symbols": sorted(self._latest_by_symbol.keys()),
                "decision_request_completed_count": len(self._completed),
                "decision_request_coalescing_enabled": True,
                "schema_version": "decision_request_coalescer.v1",
            }

    def _key(self, symbol: str) -> str:
        return str(symbol or "UNKNOWN").upper().strip()
