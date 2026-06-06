from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any, Mapping


@dataclass(frozen=True)
class ReadinessPromotionResult:
    state: str
    trade_eligible_data_truth: bool
    analysis_available: bool
    reason_codes: tuple[str, ...]
    missing_layers: tuple[str, ...]
    hard_block_layers: tuple[str, ...]
    degraded_layers: tuple[str, ...]
    promoted_at: str
    schema_version: str = "readiness_promotion.v1"

    def to_dict(self) -> dict[str, Any]:
        row = asdict(self)
        row["reason_codes"] = list(self.reason_codes)
        row["missing_layers"] = list(self.missing_layers)
        row["hard_block_layers"] = list(self.hard_block_layers)
        row["degraded_layers"] = list(self.degraded_layers)
        return row


class ReadinessPromotionGate:
    """Promote prepared state only when the minimum trade-ready layers exist."""

    REQUIRED_VERSION_LAYERS = ("quote", "option_chain", "candles", "features", "risk", "position", "broker_truth")

    def evaluate(self, prepared_state: Mapping[str, Any]) -> ReadinessPromotionResult:
        state = dict(prepared_state or {})
        versions = _mapping(state.get("state_versions") or state.get("versions"))
        missing = tuple(_strings(state.get("missing_layers")))
        if not missing:
            missing = tuple(layer for layer in self.REQUIRED_VERSION_LAYERS if not versions.get(layer))
        hard = tuple(_strings(state.get("hard_block_layers")))
        degraded = tuple(_strings(state.get("degraded_layers")))
        reasons = list(_strings(state.get("reason_codes") or state.get("reasons")))
        selected_status = _status(state.get("selected_leg_executable_status"))
        mtf_status = _status(state.get("mtf_readiness"))
        risk_status = _status(state.get("risk_readiness"))
        broker_status = _status(state.get("broker_truth_readiness"))
        idempotency_status = _status(state.get("idempotency_readiness"))
        adapter_status = _status(state.get("live_data_adapter_readiness"))
        if missing:
            reasons.extend(f"WARMING_MISSING_{layer.upper()}" for layer in missing)
        if selected_status not in {"EXECUTABLE", "READY", "PASS", "OK"}:
            hard = tuple(dict.fromkeys((*hard, "selected_leg_quote_depth")))
            reasons.append("SELECTED_LEG_NOT_EXECUTABLE")
        for layer, status in (("risk", risk_status), ("broker_truth", broker_status), ("idempotency", idempotency_status)):
            if status in {"BLOCK", "BLOCKED", "FAIL", "FAILED", "HARD_BLOCK", "DATA_UNSAFE"}:
                hard = tuple(dict.fromkeys((*hard, layer)))
                reasons.append(f"{layer.upper()}_BLOCKED")
        if adapter_status in {"BLOCK", "BLOCKED", "FAIL", "FAILED", "HARD_BLOCK", "DATA_UNSAFE"}:
            hard = tuple(dict.fromkeys((*hard, "live_data_adapter")))
            reasons.append("LIVE_DATA_ADAPTER_BLOCKED")
        if mtf_status in {"DEGRADED", "WARN", "WARNING"}:
            degraded = tuple(dict.fromkeys((*degraded, "mtf")))
            reasons.append("MTF_DEGRADED")
        if hard:
            promotion = "BLOCKED"
            trade_ready = False
        elif missing:
            promotion = "WARMING"
            trade_ready = False
        elif degraded:
            promotion = "TRADE_READY_DEGRADED"
            trade_ready = True
        else:
            promotion = "TRADE_READY"
            trade_ready = True
        return ReadinessPromotionResult(
            state=promotion,
            trade_eligible_data_truth=trade_ready,
            analysis_available=True,
            reason_codes=tuple(dict.fromkeys(reasons or [promotion])),
            missing_layers=missing,
            hard_block_layers=hard,
            degraded_layers=degraded,
            promoted_at=datetime.now().isoformat(timespec="milliseconds"),
        )


def _mapping(value: Any) -> dict[str, Any]:
    if isinstance(value, Mapping):
        return {str(k): v for k, v in value.items()}
    return {}


def _status(value: Any) -> str:
    if isinstance(value, Mapping):
        return str(value.get("status") or value.get("state") or value.get("readiness_state") or "").upper()
    return str(value or "").upper()


def _strings(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [x.strip() for x in value.replace("|", ",").split(",") if x.strip()]
    if isinstance(value, (list, tuple, set)):
        return [str(x) for x in value if str(x)]
    return [str(value)]
