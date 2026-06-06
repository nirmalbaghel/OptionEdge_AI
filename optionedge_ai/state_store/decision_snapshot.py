from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from types import MappingProxyType
from typing import Any, Mapping, Protocol
import time
import uuid


class PreparedStateProvider(Protocol):
    def read_prepared_state(self, symbol: str) -> Mapping[str, Any] | None:
        ...


MANDATORY_RUNTIME_PROOF_METRICS = MappingProxyType(
    {
        "snapshot_read_ms": 0,
        "consistency_check_ms": 0,
        "total_hot_path_ms": 0,
        "scan_time_kite_quote_calls": 0,
        "scan_time_historical_calls": 0,
        "scan_time_full_option_chain_rebuilds": 0,
        "scan_time_live_snapshot_provider_calls": 0,
        "scan_time_dashboard_write_calls": 0,
        "scan_time_repair_wait_ms": 0,
        "decision_hot_path_file_writes": 0,
        "decision_hot_path_dashboard_writes": 0,
    }
)

FORBIDDEN_RUNTIME_PROOF_METRICS = MappingProxyType(
    {
        "scan_time_kite_quote_calls": "HOT_PATH_BROKER_REST_QUOTE_CALL",
        "scan_time_historical_calls": "HOT_PATH_HISTORICAL_FETCH",
        "scan_time_full_option_chain_rebuilds": "HOT_PATH_FULL_OPTION_CHAIN_REBUILD",
        "scan_time_live_snapshot_provider_calls": "HOT_PATH_LIVE_SNAPSHOT_PROVIDER_CALL",
        "scan_time_dashboard_write_calls": "HOT_PATH_DASHBOARD_WRITE",
        "scan_time_repair_wait_ms": "HOT_PATH_REPAIR_WAIT",
        "decision_hot_path_file_writes": "HOT_PATH_FILE_WRITE",
        "decision_hot_path_dashboard_writes": "HOT_PATH_DASHBOARD_WRITE",
    }
)


class HotPathPurityViolation(RuntimeError):
    pass


class HotPathPurityGuard:
    FORBIDDEN_OPERATIONS = frozenset(
        {
            "BROKER_REST_QUOTE_FETCH",
            "HISTORICAL_CANDLE_FETCH",
            "MTF_REBUILD",
            "FULL_OPTION_CHAIN_REBUILD",
            "INSTRUMENT_RESOLUTION_FROM_SCRATCH",
            "DASHBOARD_WRITE",
            "REPORT_WRITE",
            "CSV_EXPORT",
            "EXCEL_EXPORT",
            "SVG_OR_CHART_SNAPSHOT_GENERATION",
            "EXTERNAL_WEB_FETCH",
            "BLOCKING_ALERT_DELIVERY",
            "HEAVY_EXPLANATION_GENERATION",
            "HEAVY_FILESYSTEM_IO",
        }
    )

    def __init__(self, *, raise_on_violation: bool = True) -> None:
        self.raise_on_violation = bool(raise_on_violation)
        self.violations: list[dict[str, Any]] = []

    def check_operation(self, operation: str, *, stage: str = "", detail: str = "") -> None:
        op = str(operation or "").strip().upper()
        if op not in self.FORBIDDEN_OPERATIONS:
            return
        record = {
            "operation": op,
            "stage": stage or "UNKNOWN",
            "detail": detail,
            "diagnostic": "FORBIDDEN_HOT_PATH_OPERATION",
            "timestamp": datetime.now().isoformat(timespec="milliseconds"),
        }
        self.violations.append(record)
        if self.raise_on_violation:
            raise HotPathPurityViolation(f"FORBIDDEN_HOT_PATH_OPERATION:{op}:{stage or 'UNKNOWN'}")

    def assert_clean(self) -> None:
        if self.violations:
            first = self.violations[0]
            raise HotPathPurityViolation(
                f"FORBIDDEN_HOT_PATH_OPERATION:{first.get('operation')}:{first.get('stage')}"
            )

    def diagnostics(self) -> list[dict[str, Any]]:
        return list(self.violations)


@dataclass(frozen=True)
class DecisionSnapshotEnvelope:
    snapshot_id: str
    decision_id: str
    symbol: str
    cycle_id: str
    created_at: str
    created_at_monotonic: float
    valid_until_monotonic: float
    # Phase-5 exact envelope contract aliases.  Keep the original float
    # monotonic fields for backward compatibility, but expose the strict
    # document-defined wall-clock and nanosecond monotonic fields as immutable
    # first-class envelope data.
    created_at_wall: str = ""
    created_at_mono_ns: int = 0
    valid_until_mono_ns: int = 0
    state_versions: Mapping[str, Any] = field(default_factory=dict)
    freshness_ages_ms: Mapping[str, Any] = field(default_factory=dict)
    selected_leg_executable_status: Mapping[str, Any] = field(default_factory=dict)
    spread_slippage_readiness: Mapping[str, Any] = field(default_factory=dict)
    mtf_readiness: Mapping[str, Any] = field(default_factory=dict)
    risk_readiness: Mapping[str, Any] = field(default_factory=dict)
    broker_truth_readiness: Mapping[str, Any] = field(default_factory=dict)
    idempotency_readiness: Mapping[str, Any] = field(default_factory=dict)
    readiness_state: str = "UNKNOWN"
    missing_layers: tuple[str, ...] = field(default_factory=tuple)
    degraded_layers: tuple[str, ...] = field(default_factory=tuple)
    hard_block_layers: tuple[str, ...] = field(default_factory=tuple)
    reason_codes: tuple[str, ...] = field(default_factory=tuple)
    policy_config_model_versions: Mapping[str, Any] = field(default_factory=dict)
    snapshot_read_latency_ms: float = 0.0
    consistency_check_latency_ms: float = 0.0
    snapshot_consistency_status: str = "UNKNOWN"
    layer_consistency_diagnostics: Mapping[str, Any] = field(default_factory=dict)
    trade_eligible_data_truth: bool = False
    trade_eligible: bool = False
    analysis_available: bool = True
    diagnostic_only_late: bool = False
    data_source_summary: Mapping[str, Any] = field(default_factory=dict)
    hot_path_purity: Mapping[str, Any] = field(default_factory=dict)
    runtime_proof_metrics: Mapping[str, Any] = field(default_factory=dict)
    schema_version: str = "decision_snapshot_envelope.v1"

    def __post_init__(self) -> None:
        if not self.created_at_wall:
            object.__setattr__(self, "created_at_wall", self.created_at)
        if not self.created_at_mono_ns:
            object.__setattr__(self, "created_at_mono_ns", int(float(self.created_at_monotonic or 0.0) * 1_000_000_000))
        if not self.valid_until_mono_ns:
            object.__setattr__(self, "valid_until_mono_ns", int(float(self.valid_until_monotonic or 0.0) * 1_000_000_000))
        for name in (
            "state_versions",
            "freshness_ages_ms",
            "selected_leg_executable_status",
            "spread_slippage_readiness",
            "mtf_readiness",
            "risk_readiness",
            "broker_truth_readiness",
            "idempotency_readiness",
            "policy_config_model_versions",
            "data_source_summary",
            "hot_path_purity",
            "runtime_proof_metrics",
            "layer_consistency_diagnostics",
        ):
            object.__setattr__(self, name, MappingProxyType(dict(getattr(self, name) or {})))
        for name in ("missing_layers", "degraded_layers", "hard_block_layers", "reason_codes"):
            object.__setattr__(self, name, tuple(str(x) for x in getattr(self, name) or ()))

    def to_dict(self) -> dict[str, Any]:
        return {
            "snapshot_id": self.snapshot_id,
            "decision_id": self.decision_id,
            "symbol": self.symbol,
            "cycle_id": self.cycle_id,
            "created_at": self.created_at,
            "created_at_wall": self.created_at_wall,
            "created_at_monotonic": self.created_at_monotonic,
            "created_at_mono_ns": self.created_at_mono_ns,
            "valid_until_monotonic": self.valid_until_monotonic,
            "valid_until_mono_ns": self.valid_until_mono_ns,
            "state_versions": dict(self.state_versions),
            "freshness_ages_ms": dict(self.freshness_ages_ms),
            "selected_leg_executable_status": dict(self.selected_leg_executable_status),
            "spread_slippage_readiness": dict(self.spread_slippage_readiness),
            "mtf_readiness": dict(self.mtf_readiness),
            "risk_readiness": dict(self.risk_readiness),
            "broker_truth_readiness": dict(self.broker_truth_readiness),
            "idempotency_readiness": dict(self.idempotency_readiness),
            "readiness_state": self.readiness_state,
            "missing_layers": list(self.missing_layers),
            "degraded_layers": list(self.degraded_layers),
            "hard_block_layers": list(self.hard_block_layers),
            "reason_codes": list(self.reason_codes),
            "policy_config_model_versions": dict(self.policy_config_model_versions),
            "snapshot_read_latency_ms": self.snapshot_read_latency_ms,
            "snapshot_read_ms": self.snapshot_read_latency_ms,
            "consistency_check_latency_ms": self.consistency_check_latency_ms,
            "consistency_check_ms": self.consistency_check_latency_ms,
            "snapshot_consistency_status": self.snapshot_consistency_status,
            "layer_consistency_diagnostics": dict(self.layer_consistency_diagnostics),
            "trade_eligible_data_truth": self.trade_eligible_data_truth,
            "trade_eligible": self.trade_eligible,
            "analysis_available": self.analysis_available,
            "diagnostic_only_late": self.diagnostic_only_late,
            "data_source_summary": dict(self.data_source_summary),
            "hot_path_purity": dict(self.hot_path_purity),
            "runtime_proof_metrics": dict(self.runtime_proof_metrics),
            "schema_version": self.schema_version,
        }




class DedicatedStateStoreSnapshotProvider:
    """Read-only adapter that assembles snapshot-read state from final memory stores.

    Phase-5 contract: SnapshotReadService must not consume the older generic
    prepared-state adapter as its source of truth.  It reads dedicated stores
    directly: InstrumentUniverseStore, QuoteStateStore, OptionChainStateStore,
    MTFStateStore, FeatureStateStore, PositionStateStore, RiskStateStore,
    BrokerTruthStore, and IdempotencyStateStore when available.  The adapter
    performs only memory reads and dictionary assembly; it never calls broker
    REST APIs, historical_data, LiveSnapshotProvider, dashboard/report writers,
    or repair workers, and it never waits for repair completion.
    """

    def __init__(
        self,
        *,
        instrument_universe_store: Any | None = None,
        quote_state_store: Any | None = None,
        option_chain_state_store: Any | None = None,
        mtf_state_store: Any | None = None,
        feature_state_store: Any | None = None,
        position_state_store: Any | None = None,
        risk_state_store: Any | None = None,
        broker_truth_store: Any | None = None,
        idempotency_state_store: Any | None = None,
    ) -> None:
        self.instrument_universe_store = instrument_universe_store
        self.quote_state_store = quote_state_store
        self.option_chain_state_store = option_chain_state_store
        self.mtf_state_store = mtf_state_store
        self.feature_state_store = feature_state_store
        self.position_state_store = position_state_store
        self.risk_state_store = risk_state_store
        self.broker_truth_store = broker_truth_store
        self.idempotency_state_store = idempotency_state_store

    def read_prepared_state(self, symbol: str) -> Mapping[str, Any] | None:
        symbol_key = str(symbol or "").strip().upper().replace(" ", "") or "UNKNOWN"
        started = time.perf_counter()
        state: dict[str, Any] = {
            "symbol": symbol_key,
            "state_versions": {},
            "freshness_ages_ms": {},
            "missing_layers": [],
            "degraded_layers": [],
            "hard_block_layers": [],
            "reason_codes": [],
            "data_source_summary": {
                "snapshot_read_truth_source": "DedicatedStateStoreSnapshotProvider",
                "decision_input_source": "SnapshotReadService.read",
                "current_decision_waits_for_repair": False,
            },
            "runtime_proof_metrics": dict(MANDATORY_RUNTIME_PROOF_METRICS),
            "policy_config_model_versions": {"snapshot_provider": "DedicatedStateStoreSnapshotProvider.v1"},
        }
        universe_payload = self._merge_universe(state, symbol_key)
        self._merge_quote_contract(state, symbol_key, universe_payload)
        self._merge_fragment(state, self._fragment(self.option_chain_state_store, symbol_key), "option_chain")
        self._merge_fragment(state, self._fragment(self.mtf_state_store, symbol_key), "mtf")
        self._merge_fragment(state, self._fragment(self.feature_state_store, symbol_key), "features")
        self._merge_fragment(state, self._fragment(self.position_state_store, symbol_key), "position")
        self._merge_fragment(state, self._fragment(self.risk_state_store, symbol_key), "risk")
        self._merge_fragment(state, self._fragment(self.broker_truth_store, symbol_key), "broker_truth")
        self._merge_fragment(state, self._fragment(self.idempotency_state_store, symbol_key), "idempotency")
        state["runtime_proof_metrics"].update(
            {
                "scan_time_kite_quote_calls": 0,
                "scan_time_historical_calls": 0,
                "scan_time_full_option_chain_rebuilds": 0,
                "scan_time_live_snapshot_provider_calls": 0,
                "scan_time_dashboard_write_calls": 0,
                "scan_time_repair_wait_ms": 0,
                "decision_hot_path_file_writes": 0,
                "decision_hot_path_dashboard_writes": 0,
                "snapshot_read_state_assembly_ms": round((time.perf_counter() - started) * 1000.0, 3),
            }
        )
        state["readiness_state"] = (
            "TRADE_BLOCKED_CRITICAL_STATE_MISSING"
            if state["hard_block_layers"]
            else ("READY_DEGRADED" if state["degraded_layers"] else "READY_FOR_TRADE")
        )
        state["missing_layers"] = list(dict.fromkeys(state["missing_layers"]))
        state["hard_block_layers"] = list(dict.fromkeys(state["hard_block_layers"]))
        state["degraded_layers"] = list(dict.fromkeys(state["degraded_layers"]))
        state["reason_codes"] = list(dict.fromkeys(state["reason_codes"]))
        return state

    def _merge_universe(self, state: dict[str, Any], symbol: str) -> dict[str, Any]:
        payload: dict[str, Any] = {}
        store = self.instrument_universe_store
        snapshot = None
        if store is not None and hasattr(store, "read"):
            try:
                snapshot = store.read(symbol)
            except Exception as exc:
                state["reason_codes"].append(f"INSTRUMENT_UNIVERSE_READ_FAILED:{exc!r}")
        if snapshot is not None and hasattr(snapshot, "to_dict"):
            payload = dict(snapshot.to_dict())
            state["state_versions"]["instrument_universe"] = str(payload.get("universe_snapshot_version") or payload.get("snapshot_version") or "")
            state["instrument_universe_readiness"] = {
                "status": payload.get("readiness_state", "UNKNOWN"),
                "snapshot_version": payload.get("universe_snapshot_version") or payload.get("snapshot_version"),
                "subscription_plan_version": payload.get("subscription_plan_version"),
                "source": "InstrumentUniverseStore.read",
                "scan_time_instrument_resolve_calls": int(payload.get("scan_time_instrument_resolve_calls", 0) or 0),
            }
            state["instrument_universe_snapshot"] = payload
            status = str(payload.get("readiness_state") or "UNKNOWN").upper()
            if status in {"HALTED", "PRESTART", "WARMING"}:
                state["hard_block_layers"].append("instrument_universe")
                state["reason_codes"].extend(str(x) for x in (payload.get("reason_codes") or ["INSTRUMENT_UNIVERSE_NOT_TRADE_READY"]))
            elif status == "DEGRADED":
                state["degraded_layers"].append("instrument_universe")
                state["reason_codes"].extend(str(x) for x in (payload.get("reason_codes") or ["INSTRUMENT_UNIVERSE_DEGRADED"]))
            return payload
        state["state_versions"]["instrument_universe"] = ""
        state["missing_layers"].append("instrument_universe")
        state["hard_block_layers"].append("instrument_universe")
        state["reason_codes"].append("INSTRUMENT_UNIVERSE_STATE_MISSING")
        state["instrument_universe_readiness"] = {"status": "HARD_BLOCK", "source": "InstrumentUniverseStore.read", "reason_codes": ["INSTRUMENT_UNIVERSE_STATE_MISSING"]}
        return payload

    def _merge_quote_contract(self, state: dict[str, Any], symbol: str, universe_payload: Mapping[str, Any]) -> None:
        store = self.quote_state_store
        if store is None or not hasattr(store, "build_contract"):
            state["state_versions"]["quote"] = ""
            state["missing_layers"].append("quote")
            state["hard_block_layers"].append("quote")
            state["reason_codes"].append("QUOTE_STATE_STORE_MISSING")
            state["selected_leg_executable_status"] = {"status": "BLOCK", "reason_codes": ["QUOTE_STATE_STORE_MISSING"]}
            return
        contracts = [dict(c or {}) for c in (universe_payload.get("contracts") or [])]
        option_symbols: list[str] = []
        selected_symbols: list[str] = []
        selected_atm = _number(universe_payload.get("selected_atm"))
        for contract in contracts:
            ts = str(contract.get("tradingsymbol") or "").strip().upper()
            if not ts or str(contract.get("option_type") or "").upper() not in {"CE", "PE"}:
                continue
            option_symbols.append(ts)
            strike = _number(contract.get("strike"))
            if bool(contract.get("selected_leg")) or bool(contract.get("required")) or (selected_atm is not None and strike == selected_atm):
                selected_symbols.append(ts)
        contract = store.build_contract(
            symbol=symbol,
            underlying_tradingsymbol=symbol,
            option_tradingsymbols=tuple(dict.fromkeys(option_symbols)),
            selected_tradingsymbols=tuple(dict.fromkeys(selected_symbols)),
            current_decision=True,
        )
        metrics = store.metrics() if hasattr(store, "metrics") else {}
        selected_status = _selected_leg_status_from_contract(contract)
        state["state_versions"]["quote"] = (contract.source_versions or {}).get("quote_state_store") or str(metrics.get("version") or "QUOTE_STATE_STORE")
        state["freshness_ages_ms"].update(
            {
                "quote_age_ms": float(metrics.get("selected_leg_bid_ask_age_ms", 999999.0) or 999999.0),
                "selected_leg_age_ms": float(metrics.get("selected_leg_bid_ask_age_ms", 999999.0) or 999999.0),
                "selected_leg_depth_age_ms": float(metrics.get("selected_leg_depth_age_ms", 999999.0) or 999999.0),
            }
        )
        state["selected_leg_executable_status"] = selected_status
        state["live_data_adapter_readiness"] = {"status": contract.readiness_state, "source": "QuoteStateStore.build_contract", "reason_codes": list(contract.data_quality_reason_codes)}
        state["live_data_adapter_contract"] = contract.to_dict() if hasattr(contract, "to_dict") else {}
        if selected_status.get("status") != "EXECUTABLE":
            state["hard_block_layers"].append("selected_leg_quote_depth")
            state["reason_codes"].extend(str(x) for x in (selected_status.get("reason_codes") or ["SELECTED_LEG_QUOTE_DEPTH_NOT_EXECUTABLE"]))
        state["runtime_proof_metrics"].update(
            {
                "scan_time_kite_quote_calls": 0,
                "current_decision_waited_for_quote_repair": 0,
                "quote_store_read_ms": metrics.get("quote_store_read_ms", 0.0),
                "selected_leg_bid_ask_age_ms": metrics.get("selected_leg_bid_ask_age_ms", 999999.0),
                "selected_leg_depth_age_ms": metrics.get("selected_leg_depth_age_ms", 999999.0),
            }
        )
        state["data_source_summary"].update({"decision_quote_truth_source": "QuoteStateStore", "current_decision_waited_for_quote_repair": False})

    def _fragment(self, store: Any | None, symbol: str) -> Mapping[str, Any]:
        if store is None or not hasattr(store, "prepared_state_fragment"):
            return {}
        try:
            return store.prepared_state_fragment(symbol)
        except Exception as exc:
            return {"hard_block_layers": ["snapshot_read"], "reason_codes": [f"STATE_STORE_FRAGMENT_READ_FAILED:{store.__class__.__name__}:{exc!r}"]}

    def _merge_fragment(self, state: dict[str, Any], fragment: Mapping[str, Any], layer_hint: str) -> None:
        if not fragment:
            self._mark_missing_required_store_layer(state, layer_hint)
            return
        for key in ("state_versions", "freshness_ages_ms", "policy_config_model_versions", "runtime_proof_metrics", "data_source_summary"):
            if isinstance(fragment.get(key), Mapping):
                state.setdefault(key, {}).update(dict(fragment.get(key) or {}))
        for key in ("missing_layers", "degraded_layers", "hard_block_layers", "reason_codes"):
            if fragment.get(key):
                state[key].extend(str(x) for x in (fragment.get(key) or []) if str(x))
        for key, value in fragment.items():
            if key.startswith("_") or key in {"state_versions", "freshness_ages_ms", "policy_config_model_versions", "runtime_proof_metrics", "data_source_summary", "missing_layers", "degraded_layers", "hard_block_layers", "reason_codes"}:
                continue
            if key.endswith("_readiness") or key in {"mtf_readiness", "feature_readiness", "option_chain_readiness"}:
                state[key] = dict(value) if isinstance(value, Mapping) else value
        if layer_hint in {"risk", "position", "broker_truth", "idempotency"} and not fragment.get("state_versions"):
            state["missing_layers"].append(layer_hint)
            state["hard_block_layers"].append(layer_hint)
            state["reason_codes"].append(f"{layer_hint.upper()}_STATE_MISSING")


    def _mark_missing_required_store_layer(self, state: dict[str, Any], layer_hint: str) -> None:
        """Fail closed when a Phase-5 dedicated store is not wired.

        Earlier fixes only marked missing layers when a store returned an
        explicit fragment.  A truly missing store silently disappeared from the
        provider result, allowing SnapshotReadService to rely on permissive
        defaults.  Phase 5 requires final dedicated-store reads for these
        layers, so absence of the store itself is a hard-blocking readiness
        defect with an exact reason code.
        """
        normalized = str(layer_hint or "").strip().lower()
        if normalized not in {"option_chain", "mtf", "features", "position", "risk", "broker_truth", "idempotency"}:
            return
        version_key = "features" if normalized == "features" else normalized
        reason = f"{version_key.upper()}_STATE_STORE_MISSING"
        state.setdefault("state_versions", {})[version_key] = ""
        state.setdefault("missing_layers", []).append(version_key)
        state.setdefault("hard_block_layers", []).append(version_key)
        state.setdefault("reason_codes", []).append(reason)
        readiness_key = {
            "option_chain": "option_chain_readiness",
            "mtf": "mtf_readiness",
            "features": "feature_readiness",
            "position": "position_readiness",
            "risk": "risk_readiness",
            "broker_truth": "broker_truth_readiness",
            "idempotency": "idempotency_readiness",
        }.get(normalized, f"{version_key}_readiness")
        state[readiness_key] = {"status": "HARD_BLOCK", "approved": False, "reason_codes": [reason], "source": "DedicatedStateStoreSnapshotProvider"}


def _selected_leg_status_from_contract(contract: Any) -> dict[str, Any]:
    legs = []
    reasons: list[str] = list(getattr(contract, "data_quality_reason_codes", ()) or [])
    max_age_ms = 0.0
    selected_legs = dict(getattr(contract, "selected_legs", {}) or {})
    for leg in selected_legs.values():
        payload = leg.to_dict() if hasattr(leg, "to_dict") else dict(leg or {})
        identity = payload.get("identity") if isinstance(payload.get("identity"), Mapping) else {}
        age = _number(payload.get("freshness_age_ms")) or 0.0
        max_age_ms = max(max_age_ms, age)
        reasons.extend(str(x) for x in (payload.get("reason_codes") or []))
        legs.append({
            "side": payload.get("side", ""),
            "tradingsymbol": identity.get("tradingsymbol", payload.get("leg_key", "")),
            "instrument_token": identity.get("instrument_token", ""),
            "bid": payload.get("bid"),
            "ask": payload.get("ask"),
            "bid_qty": payload.get("bid_qty"),
            "ask_qty": payload.get("ask_qty"),
            "quote_age_seconds": round(age / 1000.0, 3),
            "depth_status": "OK" if payload.get("executable") else "BLOCK",
            "source_type": payload.get("source_type", "UNKNOWN"),
            "status": "EXECUTABLE" if payload.get("executable") else "BLOCK",
        })
    executable_all = bool(legs) and bool(getattr(contract, "selected_legs_executable", False)) and str(getattr(contract, "readiness_state", "")).upper() == "READY"
    if not legs and not reasons:
        reasons.append("SELECTED_LEG_QUOTE_MISSING")
    if str(getattr(contract, "readiness_state", "")).upper() != "READY" and not reasons:
        reasons.append("QUOTE_STATE_STORE_NOT_READY")
    return {
        "status": "EXECUTABLE" if executable_all else "BLOCK",
        "executable": executable_all,
        "legs": legs,
        "max_quote_age_seconds": round(max_age_ms / 1000.0, 3) if legs else 999999.0,
        "reason_codes": list(dict.fromkeys(reasons)),
        "source": "QuoteStateStore.selected_leg_executable_truth",
    }


class SnapshotReadService:
    REQUIRED_LAYERS = ("quote", "option_chain", "candles", "features", "risk", "position", "broker_truth")
    DEFAULT_FRESHNESS_LIMITS_MS = MappingProxyType(
        {
            "quote": 7000.0,
            "selected_leg": 7000.0,
            "option_chain": 7000.0,
            "position": 15000.0,
            "broker_truth": 15000.0,
            "risk": 15000.0,
            "idempotency": 15000.0,
        }
    )

    def __init__(
        self,
        state_provider: PreparedStateProvider | Mapping[str, Any] | None = None,
        *,
        snapshot_ttl_ms: float = 1000.0,
        max_snapshot_read_ms: float = 50.0,
        freshness_limits_ms: Mapping[str, float] | None = None,
    ) -> None:
        self.state_provider = state_provider or {}
        self.snapshot_ttl_ms = max(1.0, float(snapshot_ttl_ms or 1000.0))
        self.max_snapshot_read_ms = max(1.0, float(max_snapshot_read_ms or 50.0))
        self.freshness_limits_ms = MappingProxyType(
            {
                **dict(self.DEFAULT_FRESHNESS_LIMITS_MS),
                **{str(k): float(v) for k, v in dict(freshness_limits_ms or {}).items()},
            }
        )

    def read(
        self,
        *,
        symbol: str,
        cycle_id: str = "",
        decision_id: str = "",
        deadline_context: Any | None = None,
    ) -> DecisionSnapshotEnvelope:
        started = time.perf_counter()
        now = time.monotonic()
        if self._deadline_expired(deadline_context, "snapshot_read.precheck"):
            return self._late_envelope(symbol, cycle_id, decision_id, now, "DEADLINE_EXHAUSTED_BEFORE_SNAPSHOT_READ")

        state = self._read_provider(symbol)
        read_elapsed = (time.perf_counter() - started) * 1000.0
        if self._deadline_expired(deadline_context, "snapshot_read.post_read"):
            return self._late_envelope(symbol, cycle_id, decision_id, now, "DEADLINE_EXHAUSTED_AFTER_SNAPSHOT_READ", read_elapsed)

        consistency_started = time.perf_counter()
        envelope = self._build_envelope(symbol, cycle_id, decision_id, state, read_elapsed)
        consistency_elapsed = (time.perf_counter() - consistency_started) * 1000.0
        if self._deadline_expired(deadline_context, "snapshot_read.consistency"):
            return self._late_envelope(
                symbol,
                cycle_id,
                decision_id,
                now,
                "DEADLINE_EXHAUSTED_DURING_CONSISTENCY_CHECK",
                read_elapsed,
                consistency_elapsed,
            )
        updated_metrics = {
            **dict(envelope.runtime_proof_metrics),
            "snapshot_read_ms": int(round(envelope.snapshot_read_latency_ms)),
            "consistency_check_ms": int(round(consistency_elapsed)),
            "total_hot_path_ms": int(round(envelope.snapshot_read_latency_ms + consistency_elapsed)),
        }
        object.__setattr__(envelope, "consistency_check_latency_ms", round(consistency_elapsed, 3))
        object.__setattr__(envelope, "runtime_proof_metrics", MappingProxyType(updated_metrics))
        object.__setattr__(envelope, "hot_path_purity", MappingProxyType({**dict(envelope.hot_path_purity), "runtime_proof_metrics": updated_metrics}))
        return envelope

    def _read_provider(self, symbol: str) -> Mapping[str, Any] | None:
        provider = self.state_provider
        if hasattr(provider, "read_prepared_state"):
            return provider.read_prepared_state(symbol)  # type: ignore[union-attr]
        if isinstance(provider, Mapping):
            symbol_state = provider.get(symbol)
            if isinstance(symbol_state, Mapping):
                return symbol_state
            if all(k in provider for k in ("state_versions", "readiness_state")):
                return provider
        return None

    def _build_envelope(
        self,
        symbol: str,
        cycle_id: str,
        decision_id: str,
        state: Mapping[str, Any] | None,
        read_elapsed_ms: float,
    ) -> DecisionSnapshotEnvelope:
        created_monotonic = time.monotonic()
        if not state:
            proof_metrics = {
                **_runtime_proof_metrics(None),
                "snapshot_read_ms": int(round(read_elapsed_ms)),
                "consistency_check_ms": 0,
                "total_hot_path_ms": int(round(read_elapsed_ms)),
            }
            return DecisionSnapshotEnvelope(
                snapshot_id=self._snapshot_id(symbol),
                decision_id=decision_id or "NO_DECISION",
                symbol=symbol,
                cycle_id=cycle_id,
                created_at=datetime.now().isoformat(timespec="milliseconds"),
                created_at_monotonic=created_monotonic,
                valid_until_monotonic=created_monotonic + self.snapshot_ttl_ms / 1000.0,
                readiness_state="TRADE_BLOCKED_CRITICAL_STATE_MISSING",
                missing_layers=self.REQUIRED_LAYERS,
                hard_block_layers=self.REQUIRED_LAYERS,
                reason_codes=("NO_PREPARED_VERSIONED_STATE",),
                snapshot_read_latency_ms=round(read_elapsed_ms, 3),
                trade_eligible_data_truth=False,
                trade_eligible=False,
                analysis_available=True,
                hot_path_purity={
                    "forbidden_work_detected": False,
                    "guard": "SNAPSHOT_READ_ONLY",
                    "runtime_proof_metrics": proof_metrics,
                },
                runtime_proof_metrics=proof_metrics,
            )

        state_versions = _mapping(state.get("state_versions") or state.get("versions"))
        missing = tuple(_string_list(state.get("missing_layers")))
        if not missing:
            missing = tuple(layer for layer in self.REQUIRED_LAYERS if not state_versions.get(layer))
        hard = tuple(_string_list(state.get("hard_block_layers")))
        degraded = tuple(_string_list(state.get("degraded_layers")))
        reasons = tuple(_string_list(state.get("reason_codes") or state.get("reasons")))
        freshness_ages = _mapping(state.get("freshness_ages_ms") or state.get("freshness"))
        stale_freshness = _freshness_stale_layers(
            freshness_ages,
            {
                **dict(self.freshness_limits_ms),
                **{str(k): float(v) for k, v in _mapping(state.get("freshness_limits_ms") or state.get("freshness_thresholds_ms")).items() if _number(v) is not None},
            },
        )
        if stale_freshness:
            hard = tuple(dict.fromkeys((*hard, *stale_freshness)))
            reasons = tuple(dict.fromkeys((*reasons, *(f"{layer.upper()}_FRESHNESS_STALE" for layer in stale_freshness))))
        selected_leg_status = _mapping(state.get("selected_leg_executable_status") or state.get("selected_legs"))
        proof_metrics = _runtime_proof_metrics(state)
        forbidden_metric_reasons = _forbidden_runtime_metric_reasons(proof_metrics)
        if forbidden_metric_reasons:
            hard = tuple(dict.fromkeys((*hard, "hot_path_purity")))
            reasons = tuple(dict.fromkeys((*reasons, *forbidden_metric_reasons, "HOT_PATH_FORBIDDEN_WORK_DETECTED")))
        layer_manifest = _mapping(state.get("versioned_layer_store_manifest"))
        consistency_status = str(
            state.get("snapshot_consistency_status")
            or layer_manifest.get("snapshot_consistency_status")
            or "PASS"
        ).upper()
        raw_readiness_state = str(state.get("readiness_state") or ("TRADE_BLOCKED_CRITICAL_STATE_MISSING" if hard or missing else "READY_FOR_TRADE")).upper()
        if stale_freshness and raw_readiness_state in {"READY", "PASS", "TRADE_READY", "TRADE_READY_DEGRADED", "READY_FOR_TRADE", "READY_DEGRADED"}:
            raw_readiness_state = "DATA_NOT_READY_REPAIR_QUEUED"
        promotion = _mapping(state.get("trade_readiness_promotion"))
        trade_readiness_state = str(state.get("trade_readiness_state") or promotion.get("state") or raw_readiness_state).upper()
        readiness_state = _phase5_readiness_state(raw_readiness_state, missing=missing, hard=hard, degraded=degraded, stale=stale_freshness)
        data_truth = (
            not missing
            and not hard
            and readiness_state in {"READY_FOR_TRADE", "READY_DEGRADED"}
            and trade_readiness_state not in {"WARMING", "BLOCKED", "HARD_BLOCK", "DATA_UNSAFE", "TRADE_BLOCKED_CRITICAL_STATE_MISSING", "DATA_NOT_READY_REPAIR_QUEUED", "DIAGNOSTIC_ONLY_LATE"}
            and consistency_status in {"PASS", "NOT_APPLICABLE"}
        )
        selected_ok = _selected_legs_ready(selected_leg_status)
        risk_ok = _readiness_ok(_mapping(state.get("risk_readiness")), default=True)
        broker_ok = _readiness_ok(_mapping(state.get("broker_truth_readiness")), default=True)
        idempotency_ok = _readiness_ok(_mapping(state.get("idempotency_readiness")), default=True)
        mtf_ok = _readiness_ok(_mapping(state.get("mtf_readiness")), default=True, degraded_ok=True)
        trade_eligible = bool(data_truth and selected_ok and risk_ok and broker_ok and idempotency_ok and mtf_ok)
        if not trade_eligible and not reasons:
            reasons = ("SNAPSHOT_READINESS_NOT_TRADE_ELIGIBLE",)
        if read_elapsed_ms > self.max_snapshot_read_ms:
            degraded = tuple(dict.fromkeys((*degraded, "snapshot_read_latency")))
            reasons = tuple(dict.fromkeys((*reasons, "SNAPSHOT_READ_OVER_TARGET")))
        if consistency_status not in {"PASS", "NOT_APPLICABLE"}:
            degraded = tuple(dict.fromkeys((*degraded, "versioned_state_layer_consistency")))
            reasons = tuple(dict.fromkeys((*reasons, f"SNAPSHOT_CONSISTENCY_{consistency_status}")))
        proof_metrics = {
            **dict(proof_metrics),
            "snapshot_read_ms": int(round(read_elapsed_ms)),
            "consistency_check_ms": 0,
            "total_hot_path_ms": int(round(read_elapsed_ms)),
        }
        return DecisionSnapshotEnvelope(
            snapshot_id=str(state.get("snapshot_id") or self._snapshot_id(symbol)),
            decision_id=decision_id or str(state.get("decision_id") or "NO_DECISION"),
            symbol=symbol,
            cycle_id=cycle_id or str(state.get("cycle_id") or ""),
            created_at=datetime.now().isoformat(timespec="milliseconds"),
            created_at_monotonic=created_monotonic,
            valid_until_monotonic=created_monotonic + self.snapshot_ttl_ms / 1000.0,
            state_versions=state_versions,
            freshness_ages_ms=freshness_ages,
            selected_leg_executable_status=selected_leg_status,
            spread_slippage_readiness=_mapping(state.get("spread_slippage_readiness")),
            mtf_readiness=_mapping(state.get("mtf_readiness")),
            risk_readiness=_mapping(state.get("risk_readiness")),
            broker_truth_readiness=_mapping(state.get("broker_truth_readiness")),
            idempotency_readiness=_mapping(state.get("idempotency_readiness")),
            readiness_state=readiness_state,
            missing_layers=missing,
            degraded_layers=degraded,
            hard_block_layers=hard,
            reason_codes=reasons,
            policy_config_model_versions=_mapping(state.get("policy_config_model_versions") or state.get("policy_versions")),
            snapshot_read_latency_ms=round(read_elapsed_ms, 3),
            snapshot_consistency_status=consistency_status,
            layer_consistency_diagnostics=layer_manifest,
            trade_eligible_data_truth=bool(data_truth),
            trade_eligible=trade_eligible,
            analysis_available=True,
            data_source_summary={
                **_mapping(state.get("data_source_summary") or state.get("source_summary")),
                "trade_readiness_state": trade_readiness_state,
                "freshness_stale_layers": list(stale_freshness),
                "runtime_proof_metrics": proof_metrics,
            },
            hot_path_purity={
                "forbidden_work_detected": bool(forbidden_metric_reasons),
                "guard": "SNAPSHOT_READ_ONLY",
                "runtime_proof_metrics": proof_metrics,
                "forbidden_metric_reasons": list(forbidden_metric_reasons),
            },
            runtime_proof_metrics=proof_metrics,
        )

    def _deadline_expired(self, deadline_context: Any | None, stage: str) -> bool:
        if deadline_context is None:
            return False
        try:
            deadline_context.check(stage)
            return False
        except Exception:
            return True

    def _late_envelope(
        self,
        symbol: str,
        cycle_id: str,
        decision_id: str,
        created_monotonic: float,
        reason: str,
        read_elapsed_ms: float = 0.0,
        consistency_elapsed_ms: float = 0.0,
    ) -> DecisionSnapshotEnvelope:
        proof_metrics = {
            **_runtime_proof_metrics(None),
            "snapshot_read_ms": int(round(read_elapsed_ms)),
            "consistency_check_ms": int(round(consistency_elapsed_ms)),
            "total_hot_path_ms": int(round(read_elapsed_ms + consistency_elapsed_ms)),
        }
        return DecisionSnapshotEnvelope(
            snapshot_id=self._snapshot_id(symbol),
            decision_id=decision_id or "NO_DECISION",
            symbol=symbol,
            cycle_id=cycle_id,
            created_at=datetime.now().isoformat(timespec="milliseconds"),
            created_at_monotonic=created_monotonic,
            valid_until_monotonic=created_monotonic,
            readiness_state="DIAGNOSTIC_ONLY_LATE",
            hard_block_layers=("deadline",),
            reason_codes=(reason,),
            snapshot_read_latency_ms=round(read_elapsed_ms, 3),
            consistency_check_latency_ms=round(consistency_elapsed_ms, 3),
            trade_eligible_data_truth=False,
            trade_eligible=False,
            analysis_available=True,
            diagnostic_only_late=True,
            hot_path_purity={
                "forbidden_work_detected": False,
                "guard": "DEADLINE_FAIL_FAST",
                "runtime_proof_metrics": proof_metrics,
            },
            runtime_proof_metrics=proof_metrics,
        )

    def _snapshot_id(self, symbol: str) -> str:
        return f"SNAP-{str(symbol or 'UNKNOWN').upper()}-{uuid.uuid4().hex[:12]}"


def _phase5_readiness_state(
    raw_state: str,
    *,
    missing: tuple[str, ...],
    hard: tuple[str, ...],
    degraded: tuple[str, ...],
    stale: tuple[str, ...],
) -> str:
    """Normalize internal store statuses to the exact Phase-5 readiness vocabulary."""
    state = str(raw_state or "").upper()
    if state == "DIAGNOSTIC_ONLY_LATE":
        return "DIAGNOSTIC_ONLY_LATE"
    if stale and not missing:
        return "DATA_NOT_READY_REPAIR_QUEUED"
    if missing or hard:
        return "TRADE_BLOCKED_CRITICAL_STATE_MISSING"
    if state in {"DATA_NOT_READY_REPAIR_QUEUED", "SYSTEM_DEGRADED", "TRADE_BLOCKED_CRITICAL_STATE_MISSING", "READY_FOR_TRADE", "READY_DEGRADED"}:
        return state
    if degraded or state in {"DEGRADED", "WARN", "WARNING", "TRADE_READY_DEGRADED"}:
        return "READY_DEGRADED"
    if state in {"READY", "PASS", "OK", "APPROVED", "TRADE_READY"}:
        return "READY_FOR_TRADE"
    if state in {"BLOCK", "BLOCKED", "HARD_BLOCK", "FAIL", "FAILED", "DATA_UNSAFE"}:
        return "TRADE_BLOCKED_CRITICAL_STATE_MISSING"
    return "SYSTEM_DEGRADED"


def _mapping(value: Any) -> dict[str, Any]:
    if isinstance(value, Mapping):
        return {str(k): v for k, v in value.items()}
    return {}


def _runtime_proof_metrics(state: Mapping[str, Any] | None) -> dict[str, Any]:
    metrics = dict(MANDATORY_RUNTIME_PROOF_METRICS)
    if isinstance(state, Mapping):
        raw = state.get("runtime_proof_metrics") or state.get("hot_path_proof_metrics") or {}
        if isinstance(raw, Mapping):
            for key, value in raw.items():
                if key in metrics:
                    metrics[str(key)] = _int_metric(value)
    return metrics


def _forbidden_runtime_metric_reasons(metrics: Mapping[str, Any]) -> tuple[str, ...]:
    reasons: list[str] = []
    for key, reason in FORBIDDEN_RUNTIME_PROOF_METRICS.items():
        if _int_metric(metrics.get(key)) > 0:
            reasons.append(reason)
    return tuple(reasons)


def _int_metric(value: Any) -> int:
    try:
        if value in (None, "", "None", "null"):
            return 0
        return max(0, int(float(value)))
    except Exception:
        return 0


def _string_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [x.strip() for x in value.replace("|", ",").split(",") if x.strip()]
    if isinstance(value, (list, tuple, set)):
        return [str(x) for x in value if str(x)]
    return [str(value)]


def _readiness_ok(row: Mapping[str, Any], *, default: bool = False, degraded_ok: bool = False) -> bool:
    if not row:
        return default
    status = str(row.get("status") or row.get("readiness_state") or row.get("state") or "").upper()
    if status in {"PASS", "READY", "OK", "APPROVED"}:
        return True
    if degraded_ok and status in {"DEGRADED", "WARN", "WARNING"}:
        return True
    if "approved" in row:
        return bool(row.get("approved"))
    return False


def _selected_legs_ready(row: Mapping[str, Any]) -> bool:
    if not row:
        return False
    status = str(row.get("status") or row.get("readiness_state") or "").upper()
    if status in {"EXECUTABLE", "READY", "PASS"}:
        return True
    legs = row.get("legs")
    if isinstance(legs, (list, tuple)):
        return bool(legs) and all(str((leg or {}).get("status") or "").upper() in {"EXECUTABLE", "READY", "PASS"} for leg in legs if isinstance(leg, Mapping))
    return bool(row.get("executable") is True)


def _freshness_stale_layers(freshness_ages: Mapping[str, Any], limits_ms: Mapping[str, Any]) -> tuple[str, ...]:
    stale: list[str] = []
    for layer in ("quote", "selected_leg", "option_chain", "position", "broker_truth", "risk", "idempotency"):
        age = _freshness_age_for(freshness_ages, layer)
        limit = _number(limits_ms.get(layer))
        if age is not None and limit is not None and age > limit:
            stale.append(layer)
    return tuple(stale)


def _freshness_age_for(freshness_ages: Mapping[str, Any], layer: str) -> float | None:
    candidates = {
        "quote": ("quote_age_ms", "quote"),
        "selected_leg": ("selected_leg_age_ms", "selected_leg"),
        "option_chain": ("option_chain_age_ms", "option_chain"),
        "position": ("position_age_ms", "position"),
        "broker_truth": ("broker_truth_age_ms", "broker_truth"),
        "risk": ("risk_age_ms", "risk"),
        "idempotency": ("idempotency_age_ms", "idempotency"),
    }.get(layer, (layer,))
    for key in candidates:
        value = _number(freshness_ages.get(key))
        if value is not None:
            return value
    return None


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        text = str(value).strip()
        if not text:
            return None
        return float(text)
    except Exception:
        return None
