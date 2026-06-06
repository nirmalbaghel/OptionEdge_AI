from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from types import MappingProxyType
from typing import Any, Mapping
import copy
import threading
import time
import uuid


READINESS_LAYER_TO_VERSION_KEY = {
    "risk": "risk",
    "broker_truth": "broker_truth",
    "position": "position",
    "idempotency": "idempotency",
}

READINESS_LAYER_TO_FIELD = {
    "risk": "risk_readiness",
    "broker_truth": "broker_truth_readiness",
    "position": "position_readiness",
    "idempotency": "idempotency_readiness",
}


@dataclass(frozen=True)
class ExecutionReadinessSnapshot:
    symbol: str
    layer: str
    version: str
    status: str
    reason_codes: tuple[str, ...] = field(default_factory=tuple)
    payload: Mapping[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="milliseconds"))
    created_monotonic: float = field(default_factory=time.monotonic)
    schema_version: str = "execution_readiness_snapshot.v1"

    def __post_init__(self) -> None:
        object.__setattr__(self, "symbol", _key(self.symbol))
        object.__setattr__(self, "layer", str(self.layer or "unknown").lower())
        object.__setattr__(self, "status", str(self.status or "UNKNOWN").upper())
        object.__setattr__(self, "reason_codes", tuple(str(x) for x in self.reason_codes if str(x)))
        object.__setattr__(self, "payload", MappingProxyType(copy.deepcopy(dict(self.payload or {}))))

    @property
    def approved(self) -> bool:
        return self.status in {"READY", "PASS", "OK", "APPROVED", "SYNCED"}

    def age_ms(self) -> float:
        return round(max(0.0, (time.monotonic() - self.created_monotonic) * 1000.0), 3)

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "layer": self.layer,
            "version": self.version,
            "status": self.status,
            "approved": self.approved,
            "reason_codes": list(self.reason_codes),
            "payload": dict(self.payload),
            "created_at": self.created_at,
            "created_monotonic": self.created_monotonic,
            "age_ms": self.age_ms(),
            "schema_version": self.schema_version,
        }

    def prepared_state_fragment(self) -> dict[str, Any]:
        version_key = READINESS_LAYER_TO_VERSION_KEY.get(self.layer, self.layer)
        field = READINESS_LAYER_TO_FIELD.get(self.layer, f"{self.layer}_readiness")
        status = self.status
        hard = []
        reasons = list(self.reason_codes)
        if status in {"BLOCK", "BLOCKED", "FAIL", "FAILED", "HARD_BLOCK", "DATA_UNSAFE", "DESYNC"}:
            hard.append(version_key)
            reasons.append(f"{version_key.upper()}_BLOCKED")
        return {
            "state_versions": {version_key: self.version},
            field: {
                "status": status,
                "approved": self.approved,
                "reason_codes": list(self.reason_codes),
                "age_ms": self.age_ms(),
                **dict(self.payload),
            },
            "freshness_ages_ms": {f"{version_key}_age_ms": self.age_ms()},
            "hard_block_layers": hard,
            "reason_codes": list(dict.fromkeys(reasons or [status])),
        }


class ExecutionReadinessStateStore:
    def __init__(self, *, layer: str) -> None:
        self.layer = str(layer or "unknown").lower()
        self._lock = threading.RLock()
        self._snapshots: dict[str, ExecutionReadinessSnapshot] = {}
        self._publish_count = 0
        self._read_count = 0
        self._read_hit_count = 0
        self._read_miss_count = 0

    def publish(
        self,
        *,
        symbol: str,
        status: str,
        version: str = "",
        reason_codes: tuple[str, ...] | list[str] = (),
        payload: Mapping[str, Any] | None = None,
    ) -> ExecutionReadinessSnapshot:
        snapshot = ExecutionReadinessSnapshot(
            symbol=symbol,
            layer=self.layer,
            version=version or f"{self.layer}:{_key(symbol)}:{uuid.uuid4().hex[:10]}",
            status=status,
            reason_codes=tuple(reason_codes),
            payload=dict(payload or {}),
        )
        with self._lock:
            self._snapshots[_key(symbol)] = snapshot
            self._publish_count += 1
        return snapshot

    def read(self, symbol: str) -> ExecutionReadinessSnapshot | None:
        with self._lock:
            self._read_count += 1
            snapshot = self._snapshots.get(_key(symbol))
            if snapshot is None:
                self._read_miss_count += 1
                return None
            self._read_hit_count += 1
            return snapshot

    def prepared_state_fragment(self, symbol: str) -> dict[str, Any]:
        snapshot = self.read(symbol)
        if snapshot is None:
            version_key = READINESS_LAYER_TO_VERSION_KEY.get(self.layer, self.layer)
            field = READINESS_LAYER_TO_FIELD.get(self.layer, f"{self.layer}_readiness")
            return {
                "state_versions": {version_key: ""},
                field: {"status": "HARD_BLOCK", "approved": False, "reason_codes": [f"{version_key.upper()}_STATE_MISSING"]},
                "missing_layers": [version_key],
                "hard_block_layers": [version_key],
                "reason_codes": [f"{version_key.upper()}_STATE_MISSING"],
            }
        return snapshot.prepared_state_fragment()

    def metrics(self) -> dict[str, Any]:
        with self._lock:
            return {
                "schema_version": "execution_readiness_state_store_metrics.v1",
                "layer": self.layer,
                "publish_count": self._publish_count,
                "read_count": self._read_count,
                "read_hit_count": self._read_hit_count,
                "read_miss_count": self._read_miss_count,
                "symbols": sorted(self._snapshots),
                "hot_path_read_contract": f"MEMORY_ONLY_{self.layer.upper()}_READINESS_READ",
            }


class RiskStateStore(ExecutionReadinessStateStore):
    def __init__(self) -> None:
        super().__init__(layer="risk")


class BrokerTruthStore(ExecutionReadinessStateStore):
    def __init__(self) -> None:
        super().__init__(layer="broker_truth")


class PositionStateStore(ExecutionReadinessStateStore):
    def __init__(self) -> None:
        super().__init__(layer="position")


class IdempotencyStateStore(ExecutionReadinessStateStore):
    def __init__(self) -> None:
        super().__init__(layer="idempotency")


class OrderPermissionReadinessBuilder:
    """Build the single readiness map consumed by PAPER/LIVE lifecycle parity."""

    def build(
        self,
        *,
        decision_truth: Mapping[str, Any],
        kill_switch_allowed: bool = True,
        human_override_allowed: bool = True,
        audit_replay_ready: bool = True,
    ) -> dict[str, Any]:
        truth = dict(decision_truth or {})
        envelope = truth.get("decision_snapshot_envelope") if isinstance(truth.get("decision_snapshot_envelope"), Mapping) else truth
        if not isinstance(envelope, Mapping):
            envelope = {}
        return {
            "decision_truth": _gate(envelope.get("trade_eligible") is True, "DECISION_TRUTH_NOT_TRADE_ELIGIBLE"),
            "data_truth": _gate(envelope.get("trade_eligible_data_truth") is True, "DATA_TRUTH_NOT_TRADE_ELIGIBLE"),
            "risk_gateway": _readiness_gate(envelope.get("risk_readiness"), "RISK_GATEWAY_NOT_READY"),
            "broker_truth": _readiness_gate(envelope.get("broker_truth_readiness"), "BROKER_TRUTH_NOT_READY"),
            "idempotency": _readiness_gate(envelope.get("idempotency_readiness"), "IDEMPOTENCY_NOT_READY"),
            "kill_switch": _gate(kill_switch_allowed, "KILL_SWITCH_BLOCKED"),
            "human_override": _gate(human_override_allowed, "HUMAN_OVERRIDE_BLOCKED"),
            "audit_replay": _gate(audit_replay_ready, "AUDIT_REPLAY_NOT_READY"),
        }


def _gate(ok: bool, reason: str) -> dict[str, Any]:
    return {"status": "READY" if ok else "BLOCK", "approved": bool(ok), "reason": "" if ok else reason}


def _readiness_gate(value: Any, missing_reason: str) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        return {"status": "BLOCK", "approved": False, "reason": missing_reason}
    status = str(value.get("status") or value.get("state") or value.get("readiness_state") or "").upper()
    approved = status in {"READY", "PASS", "OK", "APPROVED", "SYNCED"} or value.get("approved") is True
    return {"status": "READY" if approved else "BLOCK", "approved": approved, "reason": "" if approved else (value.get("reason") or value.get("reason_codes") or missing_reason)}


def _key(symbol: Any) -> str:
    text = str(symbol or "").strip().upper().replace(" ", "")
    return "BANKNIFTY" if text == "NIFTYBANK" else text
