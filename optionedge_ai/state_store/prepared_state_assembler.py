from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Iterable, Mapping
import copy

from optionedge_ai.state_store.decision_snapshot import MANDATORY_RUNTIME_PROOF_METRICS
from optionedge_ai.state_store.versioned_layer_store import PROFESSIONAL_STATE_LAYERS


@dataclass(frozen=True)
class PreparedStateAssemblyResult:
    symbol: str
    decision_id: str
    prepared_state: Mapping[str, Any]
    status: str
    missing_layers: tuple[str, ...]
    degraded_layers: tuple[str, ...]
    hard_block_layers: tuple[str, ...]
    reason_codes: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "decision_id": self.decision_id,
            "prepared_state": copy.deepcopy(dict(self.prepared_state)),
            "status": self.status,
            "missing_layers": list(self.missing_layers),
            "degraded_layers": list(self.degraded_layers),
            "hard_block_layers": list(self.hard_block_layers),
            "reason_codes": list(self.reason_codes),
        }


class PreparedStateAssembler:
    """Merge warm-path state fragments into one SnapshotReadService input map."""

    MERGE_MAPPING_KEYS = (
        "state_versions",
        "freshness_ages_ms",
        "selected_leg_executable_status",
        "spread_slippage_readiness",
        "mtf_readiness",
        "risk_readiness",
        "broker_truth_readiness",
        "idempotency_readiness",
        "position_readiness",
        "policy_config_model_versions",
        "data_source_summary",
        "runtime_proof_metrics",
    )
    MERGE_LIST_KEYS = ("missing_layers", "degraded_layers", "hard_block_layers", "reason_codes")

    def assemble(
        self,
        *,
        symbol: str,
        decision_id: str,
        fragments: Iterable[Mapping[str, Any]],
        extra_state: Mapping[str, Any] | None = None,
        runtime_proof_metrics: Mapping[str, Any] | None = None,
    ) -> PreparedStateAssemblyResult:
        state: dict[str, Any] = {
            "snapshot_id": decision_id or f"PREPARED-{_key(symbol)}",
            "decision_id": decision_id,
            "symbol": _key(symbol),
            "created_at": datetime.now().isoformat(timespec="milliseconds"),
            "data_source_summary": {
                "hot_path_read_contract": "SNAPSHOT_READ_FROM_VERSIONED_STATE",
                "prepared_state_assembler": "MERGED_WARM_PATH_FRAGMENTS",
            },
            "runtime_proof_metrics": dict(MANDATORY_RUNTIME_PROOF_METRICS),
        }
        for fragment in fragments or ():
            self._merge_fragment(state, fragment)
        if extra_state:
            self._merge_fragment(state, extra_state)
        if runtime_proof_metrics:
            state["runtime_proof_metrics"].update({
                key: _int_metric(value)
                for key, value in dict(runtime_proof_metrics).items()
                if key in MANDATORY_RUNTIME_PROOF_METRICS
            })
        versions = dict(state.get("state_versions") or {})
        missing_layers = list(_strings(state.get("missing_layers")))
        for layer in PROFESSIONAL_STATE_LAYERS:
            if not versions.get(layer):
                missing_layers.append(layer)
        hard = list(_strings(state.get("hard_block_layers")))
        degraded = list(_strings(state.get("degraded_layers")))
        reasons = list(_strings(state.get("reason_codes")))
        if missing_layers:
            hard.extend(missing_layers)
            reasons.extend(f"{layer.upper()}_STATE_MISSING" for layer in missing_layers)
        status = "READY"
        if hard:
            status = "HARD_BLOCK"
        elif degraded:
            status = "DEGRADED"
        state["missing_layers"] = list(dict.fromkeys(missing_layers))
        state["hard_block_layers"] = list(dict.fromkeys(hard))
        state["degraded_layers"] = list(dict.fromkeys(degraded))
        state["reason_codes"] = list(dict.fromkeys(reasons or [status]))
        state["readiness_state"] = status
        state["trade_eligible_data_truth"] = status == "READY"
        state["trade_eligible"] = status == "READY"
        state["analysis_available"] = True
        return PreparedStateAssemblyResult(
            symbol=_key(symbol),
            decision_id=decision_id,
            prepared_state=copy.deepcopy(state),
            status=status,
            missing_layers=tuple(state["missing_layers"]),
            degraded_layers=tuple(state["degraded_layers"]),
            hard_block_layers=tuple(state["hard_block_layers"]),
            reason_codes=tuple(state["reason_codes"]),
        )

    def _merge_fragment(self, state: dict[str, Any], fragment: Mapping[str, Any]) -> None:
        row = copy.deepcopy(dict(fragment or {}))
        for key in self.MERGE_MAPPING_KEYS:
            value = row.pop(key, None)
            if isinstance(value, Mapping):
                state.setdefault(key, {})
                state[key].update(dict(value))
        for key in self.MERGE_LIST_KEYS:
            value = row.pop(key, None)
            if value is not None:
                state[key] = list(dict.fromkeys([*_strings(state.get(key)), *_strings(value)]))
        for key, value in row.items():
            if key.startswith("_prepared_") or key in {"trade_readiness_state", "snapshot_consistency_status"}:
                state[key] = value


def _key(symbol: Any) -> str:
    text = str(symbol or "").strip().upper().replace(" ", "")
    return "BANKNIFTY" if text == "NIFTYBANK" else text


def _strings(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [x.strip() for x in value.replace("|", ",").split(",") if x.strip()]
    if isinstance(value, (list, tuple, set)):
        return [str(x) for x in value if str(x)]
    return [str(value)]


def _int_metric(value: Any) -> int:
    try:
        if value in (None, "", "None", "null"):
            return 0
        return max(0, int(float(value)))
    except Exception:
        return 0
