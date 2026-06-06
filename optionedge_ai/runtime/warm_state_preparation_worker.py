from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Callable, Iterable, Mapping
import time

from optionedge_ai.state_store import VersionedDecisionStateRecord, VersionedDecisionStateStore


PreparedStateBuilder = Callable[..., Mapping[str, Any]]
PreparedStateReader = Callable[..., tuple[Mapping[str, Any], Any, Mapping[str, Any] | None]]
PreStatePublishHook = Callable[..., Mapping[str, Any] | None]


@dataclass(frozen=True)
class WarmStatePreparationResult:
    symbol: str
    status: str
    reason: str
    decision_id: str
    elapsed_ms: float
    provider_elapsed_ms: float = 0.0
    publish_elapsed_ms: float = 0.0
    version: str = ""
    source: str = "QuoteStateStore.current_decision_state"
    producer_stage: str = "WARM_STATE_PREPARATION"
    trade_hot_path: bool = False
    current_decision_waits_for_prepare: bool = False
    diagnostics: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out["diagnostics"] = dict(self.diagnostics or {})
        return out


class WarmStatePreparationWorker:
    """Warm-path owner for live snapshot preparation.

    Professional architecture rule: current-decision preparation reads
    continuously maintained WebSocket-first memory stores only. Broker REST
    snapshot providers are not a scan-cycle fallback.  This worker publishes
    prepared state into VersionedDecisionStateStore before the decision pipeline
    starts evaluating a symbol, but it must not call LiveSnapshotProvider.get_snapshot.
    """

    def __init__(
        self,
        *,
        snapshot_provider: Any,
        state_store: VersionedDecisionStateStore,
        prepared_state_builder: PreparedStateBuilder,
        settings: Any = None,
        mode_provider: Callable[[], Any] | None = None,
        pre_state_publish_hook: PreStatePublishHook | None = None,
        prepared_state_reader: PreparedStateReader | None = None,
    ) -> None:
        self.snapshot_provider = snapshot_provider
        self.state_store = state_store
        self.prepared_state_builder = prepared_state_builder
        self.prepared_state_reader = prepared_state_reader
        self.settings = settings
        self.mode_provider = mode_provider or (lambda: "PAPER")
        # Optional warm-runtime hook used by architecture phases to publish
        # prepared state-store layers (for example InstrumentUniverseStore) from
        # the already acquired warm bundle before the decision prepared-state map
        # is built.  It is deliberately outside the trading hot path and must
        # never be called by DecisionPipeline.run_once().
        self.pre_state_publish_hook = pre_state_publish_hook

    def prepare_symbol(
        self,
        symbol: str,
        *,
        cycle_id: str = "",
        decision_id: str = "",
        deadline_context: Any | None = None,
    ) -> WarmStatePreparationResult:
        started = time.perf_counter()
        symbol = str(symbol or "UNKNOWN").upper()
        decision_id = decision_id or f"PREP-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{symbol}"
        try:
            provider_started = time.perf_counter()
            hook_diagnostics: Mapping[str, Any] = {}
            provider_source = "QuoteStateStore.current_decision_state"
            if callable(self.prepared_state_reader):
                state, bundle, reader_diagnostics = self.prepared_state_reader(
                    instrument=symbol,
                    decision_id=decision_id,
                    mode=self.mode_provider(),
                    cycle_id=cycle_id,
                    deadline_context=deadline_context,
                )
                hook_diagnostics = dict(reader_diagnostics or {})
                provider_source = str(hook_diagnostics.get("source") or provider_source)
            else:
                # Strict Phase-2 contract: no production or scan-cycle fallback to
                # LiveSnapshotProvider.get_snapshot. The historical config key
                # runtime.allow_legacy_snapshot_provider_warm_state is treated as
                # deprecated and cannot enable current-decision REST fallback.
                # Missing memory-reader wiring is
                # a readiness/configuration defect, not a reason to fetch via REST.
                raise RuntimeError("QUOTE_STATE_PREPARED_STATE_READER_NOT_ATTACHED")
            provider_ms = round((time.perf_counter() - provider_started) * 1000.0, 3)
            publish_started = time.perf_counter()
            record = self.state_store.publish_prepared_state(
                symbol=symbol,
                prepared_state=state,
                bundle=bundle,
                ttl_ms=float(self._cfg("versioned_state.default_ttl_ms", self._cfg("versioned_state.retention_ttl_ms", 15000.0)) or 15000.0),
                source=provider_source,
                producer_stage="WARM_STATE_PREPARATION",
                diagnostics={
                    "cycle_id": cycle_id,
                    "decision_id": decision_id,
                    "trade_hot_path": False,
                    "current_decision_waits_for_prepare": False,
                    "provider_elapsed_ms": provider_ms,
                    "provider_source": provider_source,
                    "scan_time_kite_quote_calls": 0,
                    "current_decision_waited_for_quote_repair": False,
                    "pre_state_publish_hook": dict(hook_diagnostics or {}),
                },
            )
            publish_ms = round((time.perf_counter() - publish_started) * 1000.0, 3)
            return self._ok(symbol, decision_id, started, provider_ms, publish_ms, record)
        except Exception as exc:
            return WarmStatePreparationResult(
                symbol=symbol,
                status="WARM_STATE_PREPARE_FAILED",
                reason=repr(exc),
                decision_id=decision_id,
                elapsed_ms=round((time.perf_counter() - started) * 1000.0, 3),
                diagnostics={
                    "cycle_id": cycle_id,
                    "exception_class": exc.__class__.__name__,
                    "trade_hot_path": False,
                    "current_decision_waits_for_prepare": False,
                },
            )

    def prepare_symbols(self, symbols: Iterable[str], *, cycle_id: str = "") -> list[WarmStatePreparationResult]:
        return [self.prepare_symbol(str(symbol), cycle_id=cycle_id) for symbol in symbols]

    def _ok(
        self,
        symbol: str,
        decision_id: str,
        started: float,
        provider_ms: float,
        publish_ms: float,
        record: VersionedDecisionStateRecord,
    ) -> WarmStatePreparationResult:
        return WarmStatePreparationResult(
            symbol=symbol,
            status="WARM_STATE_READY",
            reason="PREPARED_STATE_PUBLISHED",
            decision_id=decision_id,
            elapsed_ms=round((time.perf_counter() - started) * 1000.0, 3),
            provider_elapsed_ms=provider_ms,
            publish_elapsed_ms=publish_ms,
            version=record.version,
            diagnostics=record.to_dict(),
        )

    def _cfg(self, key: str, default: Any) -> Any:
        getter = getattr(self.settings, "get", None)
        return getter(key, default) if callable(getter) else default
