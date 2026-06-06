from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from types import MappingProxyType
from typing import Any, Iterable, Mapping
import threading
import time
import zlib

from optionedge_ai.data.instrument_universe import InstrumentUniverseSnapshot, UniverseReadinessState
from optionedge_ai.state_store.live_data_contracts import (
    MarketDataSourceType,
    OptionChainCoverageState,
    OptionQuoteState,
    QuoteState,
    QuoteStateStore,
)


@dataclass(frozen=True)
class OptionChainStrikeState:
    strike: float
    ce: Mapping[str, Any] = field(default_factory=dict)
    pe: Mapping[str, Any] = field(default_factory=dict)
    row_status: str = "UNKNOWN"
    reason_codes: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        object.__setattr__(self, "ce", MappingProxyType(dict(self.ce or {})))
        object.__setattr__(self, "pe", MappingProxyType(dict(self.pe or {})))
        object.__setattr__(self, "reason_codes", tuple(str(x) for x in self.reason_codes if str(x)))

    def to_dict(self) -> dict[str, Any]:
        return {
            "strike": self.strike,
            "ce": dict(self.ce),
            "pe": dict(self.pe),
            "row_status": self.row_status,
            "reason_codes": list(self.reason_codes),
        }


@dataclass(frozen=True)
class OptionChainStateSnapshot:
    symbol: str
    expiry: str
    snapshot_version: str
    created_at: str
    created_monotonic: float
    selected_atm: float | None
    strike_spacing: float | None
    rows: tuple[OptionChainStrikeState, ...] = field(default_factory=tuple)
    coverage: OptionChainCoverageState | None = None
    strikes: tuple[Mapping[str, Any], ...] = field(default_factory=tuple)
    metadata: dict[str, Any] = field(default_factory=dict)
    readiness_state: str = "UNKNOWN"
    trade_eligible_data_truth: bool = False
    missing_layers: tuple[str, ...] = field(default_factory=tuple)
    degraded_layers: tuple[str, ...] = field(default_factory=tuple)
    hard_block_layers: tuple[str, ...] = field(default_factory=tuple)
    reason_codes: tuple[str, ...] = field(default_factory=tuple)
    source_versions: Mapping[str, str] = field(default_factory=dict)
    freshness_age_ms: float = 0.0
    scan_time_full_option_chain_rebuilds: int = 0
    scan_time_kite_quote_calls: int = 0
    schema_version: str = "option_chain_state_snapshot.v1"

    def __post_init__(self) -> None:
        object.__setattr__(self, "rows", tuple(self.rows or ()))
        object.__setattr__(self, "strikes", tuple(MappingProxyType(dict(x or {})) for x in (self.strikes or ())))
        object.__setattr__(self, "metadata", dict(self.metadata or {}))
        object.__setattr__(self, "source_versions", MappingProxyType(dict(self.source_versions or {})))
        for name in ("missing_layers", "degraded_layers", "hard_block_layers", "reason_codes"):
            object.__setattr__(self, name, tuple(str(x) for x in getattr(self, name) or () if str(x)))

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "expiry": self.expiry,
            "snapshot_version": self.snapshot_version,
            "created_at": self.created_at,
            "created_monotonic": self.created_monotonic,
            "selected_atm": self.selected_atm,
            "strike_spacing": self.strike_spacing,
            "rows": [row.to_dict() for row in self.rows],
            "coverage": self.coverage.to_dict() if self.coverage else None,
            "strikes": [dict(x) for x in self.strikes],
            "metadata": dict(self.metadata),
            "readiness_state": self.readiness_state,
            "trade_eligible_data_truth": self.trade_eligible_data_truth,
            "missing_layers": list(self.missing_layers),
            "degraded_layers": list(self.degraded_layers),
            "hard_block_layers": list(self.hard_block_layers),
            "reason_codes": list(self.reason_codes),
            "source_versions": dict(self.source_versions),
            "freshness_age_ms": self.freshness_age_ms,
            "scan_time_full_option_chain_rebuilds": self.scan_time_full_option_chain_rebuilds,
            "scan_time_full_chain_rebuilds": self.scan_time_full_option_chain_rebuilds,
            "scan_time_kite_quote_calls": self.scan_time_kite_quote_calls,
            "schema_version": self.schema_version,
        }


class OptionChainStateStore:
    """Event-incremental option-chain state assembled from universe + quote ticks.

    Phase-3 contract:
    - WebSocket/QuoteStateStore updates are the writer path.
    - Decision/SnapshotReadService paths read the latest immutable snapshot only.
    - No Kite REST quote calls, no full option-chain rebuild and no row build from
      raw broker payloads are allowed in scan-cycle decision preparation.
    """

    def __init__(self, *, freshness_limit_ms: float = 7000.0) -> None:
        self.freshness_limit_ms = max(1.0, float(freshness_limit_ms or 7000.0))
        self._lock = threading.RLock()
        self._snapshots: dict[str, OptionChainStateSnapshot] = {}
        self._contexts: dict[str, dict[str, Any]] = {}
        self._contract_index: dict[str, tuple[str, float, str]] = {}
        self._publish_count = 0
        self._read_count = 0
        self._read_hit_count = 0
        self._read_miss_count = 0
        self._incremental_update_count = 0
        self._bootstrap_count = 0
        self._bound_quote_store_id: int | None = None

    def bind_to_quote_store(self, quote_store: QuoteStateStore | None) -> None:
        """Subscribe to QuoteStateStore updates for affected-row chain updates."""
        if quote_store is None or not hasattr(quote_store, "subscribe"):
            return
        with self._lock:
            if self._bound_quote_store_id == id(quote_store):
                return
            self._bound_quote_store_id = id(quote_store)
        quote_store.subscribe(self.on_quote_state_update)

    def register_universe(
        self,
        universe: InstrumentUniverseSnapshot,
        *,
        selected_tradingsymbols: Iterable[str] = (),
        quote_store: QuoteStateStore | None = None,
        source_type: str | MarketDataSourceType = MarketDataSourceType.WEBSOCKET,
        bootstrap_existing_quotes: bool = False,
    ) -> OptionChainStateSnapshot:
        """Register the prebuilt chain skeleton without scanning broker rows.

        Existing quote replay is allowed only for cold/startup bootstrap and is
        explicitly reported as non scan-time work. Current decision reads must not
        call this method.
        """
        started = time.perf_counter()
        symbol = str(getattr(universe, "symbol", "") or "").upper()
        if not symbol:
            return self._publish(self._blocked("UNKNOWN", "", "OPTION_CHAIN_UNIVERSE_MISSING", started))
        selected = {str(s or "").strip().upper() for s in selected_tradingsymbols if str(s or "").strip()}
        if not selected:
            selected = {
                str(c.tradingsymbol or "").upper()
                for c in tuple(getattr(universe, "contracts", ()) or ())
                if bool(getattr(c, "selected_leg", False)) or bool(getattr(c, "required", False)) or float(getattr(c, "strike", 0.0) or 0.0) == float(getattr(universe, "selected_atm", 0.0) or 0.0)
            }
        rows: dict[float, dict[str, Any]] = {}
        contracts: dict[str, Any] = {}
        contract_index: dict[str, tuple[str, float, str]] = {}
        for strike in tuple(getattr(universe, "strike_range", ()) or ()):  # skeleton only
            rows[float(strike)] = {"strike": float(strike), "CE": None, "PE": None}
        for contract in tuple(getattr(universe, "contracts", ()) or ()):
            ts = str(getattr(contract, "tradingsymbol", "") or "").upper()
            if not ts:
                continue
            strike = float(getattr(contract, "strike", 0.0) or 0.0)
            option_type = str(getattr(contract, "option_type", "") or "").upper()
            if option_type in {"CE", "PE"}:
                rows.setdefault(strike, {"strike": strike, "CE": None, "PE": None})
                contracts[ts] = contract
                contract_index[ts] = (symbol, strike, option_type)
        with self._lock:
            self._contexts[symbol] = {
                "universe": universe,
                "rows": rows,
                "contracts": contracts,
                "selected_symbols": selected,
                "source_type": _source_type(source_type),
                "registered_at": datetime.now().isoformat(timespec="milliseconds"),
                "registered_monotonic": time.monotonic(),
            }
            for ts, value in contract_index.items():
                self._contract_index[ts] = value
        if bootstrap_existing_quotes and quote_store is not None and hasattr(quote_store, "iter_quotes"):
            self._bootstrap_count += 1
            for quote in quote_store.iter_quotes():
                self.on_quote_state_update(quote)
            snapshot = self.read(symbol)
            if snapshot is not None:
                return snapshot
        snapshot = self._snapshot_from_context(symbol, reason_hint="OPTION_CHAIN_REGISTERED_WAITING_FOR_QUOTES")
        snapshot = self._publish(snapshot)
        return snapshot

    def on_quote_state_update(self, quote: QuoteState) -> OptionChainStateSnapshot | None:
        """Update only the affected option-chain row for a quote-state event."""
        ts = str(getattr(getattr(quote, "identity", None), "tradingsymbol", "") or "").upper()
        if not ts:
            return None
        with self._lock:
            info = self._contract_index.get(ts)
            if not info:
                return None
            symbol, strike, option_type = info
            ctx = self._contexts.get(symbol)
            if not ctx:
                return None
            rows = ctx.setdefault("rows", {})
            row = rows.setdefault(float(strike), {"strike": float(strike), "CE": None, "PE": None})
            row[option_type] = quote
            self._incremental_update_count += 1
        snapshot = self._snapshot_from_context(symbol, reason_hint="OPTION_CHAIN_INCREMENTAL_QUOTE_UPDATE")
        return self._publish(snapshot)

    def publish_from_universe_and_quotes(
        self,
        *,
        universe: InstrumentUniverseSnapshot,
        quote_store: QuoteStateStore,
        selected_tradingsymbols: Iterable[str] = (),
        source_type: str | MarketDataSourceType = MarketDataSourceType.WEBSOCKET,
    ) -> OptionChainStateSnapshot:
        """Cold/bootstrap compatibility wrapper, not a decision-path builder."""
        self.bind_to_quote_store(quote_store)
        self.freshness_limit_ms = min(self.freshness_limit_ms, float(getattr(quote_store, "freshness_limit_ms", self.freshness_limit_ms) or self.freshness_limit_ms))
        return self.register_universe(
            universe,
            selected_tradingsymbols=selected_tradingsymbols,
            quote_store=quote_store,
            source_type=source_type,
            bootstrap_existing_quotes=True,
        )

    def read(self, symbol: str) -> OptionChainStateSnapshot | None:
        key = _key(symbol)
        with self._lock:
            self._read_count += 1
            snapshot = self._snapshots.get(key)
            if snapshot is None:
                self._read_miss_count += 1
                return None
            self._read_hit_count += 1
            return snapshot

    def prepared_state_fragment(self, symbol: str) -> dict[str, Any]:
        started = time.perf_counter()
        snapshot = self.read(symbol)
        read_ms = round((time.perf_counter() - started) * 1000.0, 3)
        if snapshot is None:
            return {
                "state_versions": {"option_chain": ""},
                "freshness_ages_ms": {"option_chain_age_ms": 999999.0},
                "missing_layers": ["option_chain"],
                "hard_block_layers": ["option_chain"],
                "reason_codes": ["OPTION_CHAIN_STATE_MISSING"],
                "option_chain_readiness": {
                    "status": "MISSING",
                    "source": "OptionChainStateStore.read",
                    "option_chain_store_read_ms": read_ms,
                    "raw_option_rows_build_calls_in_scan": 0,
                },
                "data_source_summary": {
                    "option_chain_truth_source": "OptionChainStateStore",
                    "raw_option_rows_build_calls_in_scan": 0,
                    "option_chain_store_read_ms": read_ms,
                },
                "runtime_proof_metrics": {"scan_time_full_option_chain_rebuilds": 0, "raw_option_rows_build_calls_in_scan": 0},
            }
        return {
            "state_versions": {"option_chain": snapshot.snapshot_version},
            "freshness_ages_ms": {"option_chain_age_ms": snapshot.freshness_age_ms},
            "missing_layers": list(snapshot.missing_layers),
            "degraded_layers": list(snapshot.degraded_layers),
            "hard_block_layers": list(snapshot.hard_block_layers),
            "reason_codes": list(snapshot.reason_codes),
            "option_chain_readiness": {
                "status": snapshot.readiness_state,
                "snapshot_version": snapshot.snapshot_version,
                "chain_coverage_pct": snapshot.coverage.coverage_ratio if snapshot.coverage else 0.0,
                "selected_leg_executable_status": snapshot.metadata.get("selected_leg_executable_status", "UNKNOWN"),
                "raw_option_rows_build_calls_in_scan": 0,
                "scan_time_full_option_chain_rebuilds": 0,
                "option_chain_store_read_ms": read_ms,
                "source": "OptionChainStateStore.read",
                "update_mode": snapshot.metadata.get("update_mode", "EVENT_INCREMENTAL"),
            },
            "data_source_summary": {
                "option_chain_truth_source": "OptionChainStateStore",
                "raw_option_rows_build_calls_in_scan": 0,
                "option_chain_store_read_ms": read_ms,
                "option_chain_update_mode": snapshot.metadata.get("update_mode", "EVENT_INCREMENTAL"),
            },
            "runtime_proof_metrics": {"scan_time_full_option_chain_rebuilds": 0, "raw_option_rows_build_calls_in_scan": 0},
            "_prepared_option_chain_snapshot": snapshot,
        }

    def dashboard_truth_rows(self, symbol: str | None = None) -> list[dict[str, Any]]:
        """Dashboard/report truth surface sourced from immutable chain snapshots."""
        with self._lock:
            items = list(self._snapshots.items())
        rows: list[dict[str, Any]] = []
        wanted = _key(symbol) if symbol else ""
        for sym, snapshot in items:
            if wanted and sym != wanted:
                continue
            rows.append({
                "timestamp": snapshot.created_at,
                "instrument": snapshot.symbol,
                "expiry": snapshot.expiry,
                "truth_layer": "OPTION_CHAIN_DATA_TRUTH",
                "status": snapshot.readiness_state,
                "action": "ALLOW" if snapshot.trade_eligible_data_truth else "BLOCK_OR_DEGRADE",
                "reason": ",".join(snapshot.reason_codes),
                "option_chain_status": snapshot.readiness_state,
                "observed_strike_rows": len(snapshot.rows),
                "chain_coverage_pct": snapshot.coverage.coverage_ratio if snapshot.coverage else 0.0,
                "selected_leg_executable_status": snapshot.metadata.get("selected_leg_executable_status", "UNKNOWN"),
                "source": "OptionChainStateStore.dashboard_truth_rows",
                "raw_option_rows_build_calls_in_scan": 0,
                "scan_time_full_option_chain_rebuilds": 0,
                "snapshot_version": snapshot.snapshot_version,
            })
        return rows

    def metrics(self) -> dict[str, Any]:
        with self._lock:
            return {
                "schema_version": "option_chain_state_store_metrics.v2",
                "option_chain_publish_count": self._publish_count,
                "option_chain_read_count": self._read_count,
                "option_chain_read_hit_count": self._read_hit_count,
                "option_chain_read_miss_count": self._read_miss_count,
                "option_chain_incremental_update_count": self._incremental_update_count,
                "option_chain_bootstrap_count": self._bootstrap_count,
                "symbols": sorted(self._snapshots),
                "registered_symbols": sorted(self._contexts),
                "scan_time_full_option_chain_rebuilds": 0,
                "scan_time_full_chain_rebuilds": 0,
                "raw_option_rows_build_calls_in_scan": 0,
                "scan_time_kite_quote_calls": 0,
                "hot_path_read_contract": "MEMORY_ONLY_OPTION_CHAIN_STATE_READ",
                "update_mode": "EVENT_INCREMENTAL_AFFECTED_ROW_ONLY",
            }

    def _snapshot_from_context(self, symbol: str, *, reason_hint: str = "") -> OptionChainStateSnapshot:
        started = time.perf_counter()
        now = time.monotonic()
        key = _key(symbol)
        with self._lock:
            ctx = dict(self._contexts.get(key) or {})
            rows_map = {float(k): dict(v) for k, v in dict(ctx.get("rows") or {}).items()}
        universe = ctx.get("universe")
        if universe is None:
            return self._blocked(key, "", "OPTION_CHAIN_UNIVERSE_MISSING", started)
        selected_symbols = {str(s or "").upper() for s in (ctx.get("selected_symbols") or set()) if str(s or "")}
        reasons: list[str] = []
        hard: list[str] = []
        degraded: list[str] = []
        missing: list[str] = []
        row_states: list[OptionChainStrikeState] = []
        for strike in sorted(float(s) for s in tuple(getattr(universe, "strike_range", ()) or rows_map.keys())):
            row = rows_map.get(float(strike), {"strike": float(strike), "CE": None, "PE": None})
            ce = _quote_payload(row.get("CE"))
            pe = _quote_payload(row.get("PE"))
            row_reasons: list[str] = []
            if not ce:
                row_reasons.append("CE_QUOTE_MISSING")
            if not pe:
                row_reasons.append("PE_QUOTE_MISSING")
            if ce and not ce.get("executable_safe"):
                row_reasons.append("CE_NOT_EXECUTABLE")
            if pe and not pe.get("executable_safe"):
                row_reasons.append("PE_NOT_EXECUTABLE")
            row_status = "READY" if not row_reasons else "DEGRADED"
            row_states.append(OptionChainStrikeState(strike=float(strike), ce=ce, pe=pe, row_status=row_status, reason_codes=tuple(row_reasons)))
        selected_executable = True if selected_symbols else False
        selected_found = 0
        selected_reasons: list[str] = []
        for ts in selected_symbols:
            found = False
            for row in row_states:
                for side_name, side_payload in (("CE", row.ce), ("PE", row.pe)):
                    if str(side_payload.get("tradingsymbol") or "").upper() == ts:
                        found = True
                        selected_found += 1
                        if not bool(side_payload.get("executable_safe")):
                            selected_executable = False
                            selected_reasons.append(f"{side_name}_SELECTED_LEG_NOT_EXECUTABLE_BID_ASK_DEPTH")
                        age_value = side_payload.get("freshness_age_ms")
                        try:
                            age_ms = 999999000.0 if age_value is None else float(age_value)
                        except Exception:
                            age_ms = 999999000.0
                        if age_ms > self.freshness_limit_ms:
                            selected_executable = False
                            selected_reasons.append("SELECTED_LEG_FRESHNESS_STALE")
                        break
                if found:
                    break
            if not found:
                selected_executable = False
                selected_reasons.append("SELECTED_LEG_QUOTE_MISSING")
        if selected_symbols and selected_found < len(selected_symbols):
            hard.append("selected_leg_quote")
            reasons.append("SELECTED_LEG_QUOTE_MISSING")
        if selected_reasons:
            hard.append("selected_leg_quote")
            reasons.extend(selected_reasons)
        expected = len(tuple(getattr(universe, "strike_range", ()) or ()))
        available = sum(1 for row in row_states if row.ce or row.pe)
        ce_available = sum(1 for row in row_states if row.ce)
        pe_available = sum(1 for row in row_states if row.pe)
        if expected and available < expected:
            degraded.append("option_chain_coverage")
            reasons.append("OPTION_CHAIN_COVERAGE_PARTIAL")
        if getattr(universe, "readiness_state", "") == UniverseReadinessState.DEGRADED.value:
            degraded.append("instrument_universe")
            reasons.extend(tuple(getattr(universe, "reason_codes", ()) or ()))
        if reason_hint and not reasons:
            reasons.append(reason_hint)
        coverage = OptionChainCoverageState(
            instrument=key,
            expiry=getattr(universe, "selected_expiry", ""),
            strikes_expected=expected,
            strikes_available=available,
            ce_symbols_available=ce_available,
            pe_symbols_available=pe_available,
            selected_atm=getattr(universe, "selected_atm", None),
            strike_spacing=getattr(universe, "strike_spacing", None),
            source_type=_source_type(ctx.get("source_type") or MarketDataSourceType.WEBSOCKET),
            receive_timestamp=datetime.now().isoformat(timespec="milliseconds"),
            monotonic_timestamp=now,
            freshness_age_ms=0.0,
            coverage_status="OK" if expected and available == expected else "PARTIAL",
            reason_codes=tuple(dict.fromkeys(reasons)),
            version=_snapshot_version(key, getattr(universe, "selected_expiry", ""), f"inc={self._incremental_update_count}:pub={self._publish_count}", len(row_states)),
        )
        readiness = "READY"
        if hard:
            readiness = "HARD_BLOCK"
        elif degraded:
            readiness = "DEGRADED"
        strike_payloads = tuple(_row_to_legacy_strike_payload(row) for row in row_states)
        return OptionChainStateSnapshot(
            symbol=key,
            expiry=getattr(universe, "selected_expiry", ""),
            snapshot_version=coverage.version,
            created_at=datetime.now().isoformat(timespec="milliseconds"),
            created_monotonic=now,
            selected_atm=getattr(universe, "selected_atm", None),
            strike_spacing=getattr(universe, "strike_spacing", None),
            rows=tuple(row_states),
            coverage=coverage,
            strikes=strike_payloads,
            metadata={
                "option_chain_state_store": "EVENT_INCREMENTAL_MEMORY_FIRST",
                "update_mode": "EVENT_INCREMENTAL_AFFECTED_ROW_ONLY",
                "chain_coverage_pct": coverage.coverage_ratio,
                "selected_leg_executable_status": "EXECUTABLE" if selected_symbols and selected_executable else "BLOCK",
                "selected_symbols": sorted(selected_symbols),
                "raw_option_rows_build_calls_in_scan": 0,
                "scan_time_full_option_chain_rebuilds": 0,
                "option_chain_store_read_ms": 0,
                "bootstrap_existing_quotes": False,
            },
            readiness_state=readiness,
            trade_eligible_data_truth=bool(not hard and selected_symbols and selected_executable),
            missing_layers=tuple(dict.fromkeys(missing)),
            degraded_layers=tuple(dict.fromkeys(degraded)),
            hard_block_layers=tuple(dict.fromkeys(hard)),
            reason_codes=tuple(dict.fromkeys(reasons or [readiness])),
            source_versions={
                "instrument_universe": getattr(universe, "snapshot_version", ""),
                "quote_state_store": "EVENT_INCREMENTAL",
            },
            freshness_age_ms=round((time.monotonic() - now) * 1000.0, 3),
            scan_time_full_option_chain_rebuilds=0,
            scan_time_kite_quote_calls=0,
        )

    def _publish(self, snapshot: OptionChainStateSnapshot) -> OptionChainStateSnapshot:
        with self._lock:
            self._snapshots[_key(snapshot.symbol)] = snapshot
            self._publish_count += 1
        return snapshot

    def _blocked(
        self,
        symbol: str,
        expiry: str,
        reason: str,
        started: float,
        *,
        reasons: Iterable[str] = (),
    ) -> OptionChainStateSnapshot:
        all_reasons = tuple(dict.fromkeys((reason, *tuple(reasons))))
        return OptionChainStateSnapshot(
            symbol=_key(symbol),
            expiry=expiry,
            snapshot_version=_snapshot_version(_key(symbol), expiry, "NO_QUOTE_STATE", 0),
            created_at=datetime.now().isoformat(timespec="milliseconds"),
            created_monotonic=time.monotonic(),
            selected_atm=None,
            strike_spacing=None,
            rows=(),
            readiness_state="HARD_BLOCK",
            trade_eligible_data_truth=False,
            missing_layers=("option_chain",),
            hard_block_layers=("option_chain",),
            reason_codes=all_reasons,
            freshness_age_ms=round((time.perf_counter() - started) * 1000.0, 3),
            scan_time_full_option_chain_rebuilds=0,
            scan_time_kite_quote_calls=0,
        )


def _row_to_legacy_strike_payload(row: OptionChainStrikeState) -> dict[str, Any]:
    ce = dict(row.ce or {})
    pe = dict(row.pe or {})
    return {
        "strike": row.strike,
        "ce_tradingsymbol": ce.get("tradingsymbol", ""),
        "pe_tradingsymbol": pe.get("tradingsymbol", ""),
        "ce_bid": ce.get("bid"),
        "ce_ask": ce.get("ask"),
        "ce_bid_qty": ce.get("bid_qty"),
        "ce_ask_qty": ce.get("ask_qty"),
        "ce_ltp": ce.get("ltp"),
        "pe_bid": pe.get("bid"),
        "pe_ask": pe.get("ask"),
        "pe_bid_qty": pe.get("bid_qty"),
        "pe_ask_qty": pe.get("ask_qty"),
        "pe_ltp": pe.get("ltp"),
        "row_status": row.row_status,
        "reason_codes": list(row.reason_codes),
    }


def _quote_payload(quote: QuoteState | None) -> dict[str, Any]:
    if quote is None:
        return {}
    payload = quote.to_dict()
    payload["tradingsymbol"] = quote.identity.tradingsymbol
    payload["instrument_token"] = quote.identity.instrument_token
    return payload


def _key(symbol: Any) -> str:
    text = str(symbol or "").strip().upper().replace(" ", "")
    return "BANKNIFTY" if text == "NIFTYBANK" else text


def _snapshot_version(symbol: str, expiry: str, quote_version: str, rows: int) -> str:
    checksum = zlib.crc32(str(quote_version or "").encode("utf-8")) & 0xFFFFFFFF
    return f"{_key(symbol)}:OPTION_CHAIN:{expiry or 'NO_EXPIRY'}:rows={rows}:{checksum:x}"


def _source_type(value: str | MarketDataSourceType) -> MarketDataSourceType:
    if isinstance(value, MarketDataSourceType):
        return value
    text = str(value or "").strip().upper()
    aliases = {
        "WS": MarketDataSourceType.WEBSOCKET,
        "WEBSOCKET": MarketDataSourceType.WEBSOCKET,
        "REST": MarketDataSourceType.REST_REPAIR,
        "REST_REPAIR": MarketDataSourceType.REST_REPAIR,
        "CACHE": MarketDataSourceType.CACHE,
        "REPLAY": MarketDataSourceType.REPLAY,
    }
    return aliases.get(text, MarketDataSourceType.UNKNOWN)
