from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, Iterable, Mapping, Optional, Sequence
import threading
import time

from optionedge_ai.data.quote_depth_parser import QuoteDepthParser


class MarketDataSourceType(str, Enum):
    WEBSOCKET = "WEBSOCKET"
    REST_REPAIR = "REST_REPAIR"
    CACHE = "CACHE"
    REPLAY = "REPLAY"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class InstrumentIdentity:
    instrument: str
    exchange: str = ""
    tradingsymbol: str = ""
    instrument_token: int | str = ""
    expiry: str = ""
    strike: float | None = None
    option_type: str = ""
    lot_size: int | None = None
    tick_size: float | None = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class QuoteInvariantFlags:
    has_ltp: bool
    has_bid: bool
    has_ask: bool
    bid_lte_ask: bool
    ltp_not_used_as_bid: bool = True
    ltp_not_used_as_ask: bool = True
    exchange_timestamp_present: bool = False
    receive_timestamp_present: bool = False

    @property
    def executable_quote_safe(self) -> bool:
        return bool(
            self.has_bid
            and self.has_ask
            and self.bid_lte_ask
            and self.ltp_not_used_as_bid
            and self.ltp_not_used_as_ask
        )

    def to_dict(self) -> Dict[str, Any]:
        out = asdict(self)
        out["executable_quote_safe"] = self.executable_quote_safe
        return out


@dataclass(frozen=True)
class DepthInvariantFlags:
    buy_depth_present: bool
    sell_depth_present: bool
    best_bid_qty_positive: bool
    best_ask_qty_positive: bool
    depth_not_synthesized_from_ltp: bool = True

    @property
    def executable_depth_safe(self) -> bool:
        return bool(
            self.buy_depth_present
            and self.sell_depth_present
            and self.best_bid_qty_positive
            and self.best_ask_qty_positive
            and self.depth_not_synthesized_from_ltp
        )

    def to_dict(self) -> Dict[str, Any]:
        out = asdict(self)
        out["executable_depth_safe"] = self.executable_depth_safe
        return out


@dataclass(frozen=True)
class QuoteState:
    identity: InstrumentIdentity
    ltp: float | None
    bid: float | None
    ask: float | None
    bid_qty: int | None = None
    ask_qty: int | None = None
    depth_buy_levels: tuple[Mapping[str, Any], ...] = field(default_factory=tuple)
    depth_sell_levels: tuple[Mapping[str, Any], ...] = field(default_factory=tuple)
    exchange_timestamp: str = ""
    receive_timestamp: str = ""
    monotonic_timestamp: float = 0.0
    source_type: MarketDataSourceType = MarketDataSourceType.UNKNOWN
    freshness_age_ms: float | None = None
    quote_invariants: QuoteInvariantFlags | None = None
    depth_invariants: DepthInvariantFlags | None = None
    data_quality_reason_codes: tuple[str, ...] = field(default_factory=tuple)
    raw_version: str = ""

    @property
    def executable_safe(self) -> bool:
        quote_ok = bool(self.quote_invariants and self.quote_invariants.executable_quote_safe)
        depth_ok = True if self.depth_invariants is None else self.depth_invariants.executable_depth_safe
        return bool(quote_ok and depth_ok)

    def to_dict(self) -> Dict[str, Any]:
        out = asdict(self)
        out["source_type"] = self.source_type.value
        out["executable_safe"] = self.executable_safe
        return out


# Phase-2 professional name: QuoteStateRecord is the immutable quote/depth/OI
# record used by WebSocket-first decision truth.  QuoteState is kept as the
# backward-compatible internal name used by existing modules/tests.
QuoteStateRecord = QuoteState


@dataclass(frozen=True)
class UnderlyingQuoteState(QuoteState):
    pass


@dataclass(frozen=True)
class OptionQuoteState(QuoteState):
    pass


@dataclass(frozen=True)
class SelectedLegExecutableState:
    leg_key: str
    identity: InstrumentIdentity
    side: str
    bid: float | None
    ask: float | None
    bid_qty: int | None
    ask_qty: int | None
    freshness_age_ms: float | None
    source_type: MarketDataSourceType
    quote_invariants: QuoteInvariantFlags
    depth_invariants: DepthInvariantFlags
    status: str
    reason_codes: tuple[str, ...] = field(default_factory=tuple)
    depth_buy_levels: tuple[Mapping[str, Any], ...] = field(default_factory=tuple)
    depth_sell_levels: tuple[Mapping[str, Any], ...] = field(default_factory=tuple)

    @property
    def executable(self) -> bool:
        return bool(
            self.status == "EXECUTABLE"
            and self.quote_invariants.executable_quote_safe
            and self.depth_invariants.executable_depth_safe
        )

    def to_dict(self) -> Dict[str, Any]:
        out = asdict(self)
        out["source_type"] = self.source_type.value
        out["executable"] = self.executable
        return out


@dataclass(frozen=True)
class OptionChainCoverageState:
    instrument: str
    expiry: str
    strikes_expected: int
    strikes_available: int
    ce_symbols_available: int
    pe_symbols_available: int
    selected_atm: float | None
    strike_spacing: float | None
    source_type: MarketDataSourceType
    exchange_timestamp: str = ""
    receive_timestamp: str = ""
    monotonic_timestamp: float = 0.0
    freshness_age_ms: float | None = None
    coverage_status: str = "UNKNOWN"
    reason_codes: tuple[str, ...] = field(default_factory=tuple)
    version: str = ""

    @property
    def coverage_ratio(self) -> float:
        if self.strikes_expected <= 0:
            return 0.0
        return round(min(1.0, max(0.0, self.strikes_available / self.strikes_expected)), 4)

    def to_dict(self) -> Dict[str, Any]:
        out = asdict(self)
        out["source_type"] = self.source_type.value
        out["coverage_ratio"] = self.coverage_ratio
        return out


@dataclass(frozen=True)
class LiveDataAdapterContract:
    symbol: str
    underlying_quote: UnderlyingQuoteState | None = None
    option_quotes: Mapping[str, OptionQuoteState] = field(default_factory=dict)
    selected_legs: Mapping[str, SelectedLegExecutableState] = field(default_factory=dict)
    option_chain_coverage: OptionChainCoverageState | None = None
    repair_requests: Mapping[str, Any] = field(default_factory=dict)
    source_versions: Mapping[str, str] = field(default_factory=dict)
    data_quality_reason_codes: tuple[str, ...] = field(default_factory=tuple)
    readiness_state: str = "UNKNOWN"

    @property
    def selected_legs_executable(self) -> bool:
        return bool(self.selected_legs) and all(leg.executable for leg in self.selected_legs.values())

    def to_dict(self) -> Dict[str, Any]:
        return {
            "symbol": self.symbol,
            "underlying_quote": self.underlying_quote.to_dict() if self.underlying_quote else None,
            "option_quotes": {k: v.to_dict() for k, v in dict(self.option_quotes).items()},
            "selected_legs": {k: v.to_dict() for k, v in dict(self.selected_legs).items()},
            "option_chain_coverage": self.option_chain_coverage.to_dict() if self.option_chain_coverage else None,
            "repair_requests": dict(self.repair_requests or {}),
            "source_versions": dict(self.source_versions),
            "data_quality_reason_codes": list(self.data_quality_reason_codes),
            "readiness_state": self.readiness_state,
            "selected_legs_executable": self.selected_legs_executable,
        }


class QuoteStateStore:
    """Versioned in-memory quote/depth state for WebSocket-first decision inputs."""

    def __init__(
        self,
        *,
        freshness_limit_ms: float = 7000.0,
        max_records: int = 12000,
        current_decision_sources: Iterable[str | MarketDataSourceType] | None = None,
    ) -> None:
        self.freshness_limit_ms = max(1.0, float(freshness_limit_ms or 7000.0))
        self.max_records = max(1, int(max_records or 12000))
        allowed = current_decision_sources or (
            MarketDataSourceType.WEBSOCKET,
            MarketDataSourceType.CACHE,
            MarketDataSourceType.REPLAY,
        )
        self.current_decision_sources = frozenset(
            (_source_type(x).value if not isinstance(x, MarketDataSourceType) else x.value)
            for x in allowed
        )
        self._lock = threading.RLock()
        self._by_token: dict[str, QuoteState] = {}
        self._by_symbol: dict[str, QuoteState] = {}
        self._publish_count = 0
        self._read_count = 0
        self._read_hit_count = 0
        self._read_miss_count = 0
        self._stale_read_count = 0
        self._source_publish_count: dict[str, int] = {}
        self._last_publish_monotonic = 0.0
        self._last_read_elapsed_ms = 0.0
        self._last_selected_bid_ask_age_ms = 999999000.0
        self._last_selected_depth_age_ms = 999999000.0
        self._last_quote_state_source = "NONE"
        self._current_decision_waited_for_quote_repair = False
        self._repair_scheduler: Any | None = None
        self._last_repair_requests: dict[str, Any] = {}
        self._subscribers: list[Any] = []

    def subscribe(self, callback: Any) -> None:
        """Register a non-blocking quote-state subscriber.

        Phase-3 option-chain state uses this to update only the affected
        contract row when a WebSocket quote arrives.  Subscribers are invoked
        after the quote record is committed; exceptions are swallowed so a
        dashboard/chain listener cannot break ingestion or decision truth.
        """
        if callback is None:
            return
        with self._lock:
            if callback not in self._subscribers:
                self._subscribers.append(callback)

    def iter_quotes(self) -> tuple[QuoteState, ...]:
        """Return immutable current quotes for cold/bootstrap diagnostics only."""
        now = time.monotonic()
        with self._lock:
            seen: set[str] = set()
            out: list[QuoteState] = []
            for quote in list(self._by_symbol.values()) + list(self._by_token.values()):
                key = _symbol_key(quote.identity.tradingsymbol) or _token_key(quote.identity.instrument_token)
                if key and key not in seen:
                    seen.add(key)
                    out.append(_quote_with_freshness(quote, _quote_age_ms(quote, now)))
            return tuple(out)

    def attach_repair_scheduler(self, scheduler: Any | None) -> None:
        """Attach the background repair scheduler without allowing current-decision waits."""
        with self._lock:
            self._repair_scheduler = scheduler

    def publish_quote(
        self,
        row: Mapping[str, Any],
        *,
        instrument: str = "",
        option: bool = False,
        source_type: str | MarketDataSourceType = MarketDataSourceType.WEBSOCKET,
        receive_timestamp: str | None = None,
        monotonic_timestamp: float | None = None,
        version: str | None = None,
    ) -> QuoteState:
        now_mono = time.monotonic() if monotonic_timestamp is None else float(monotonic_timestamp)
        payload = _normalize_quote_payload(
            row,
            instrument=instrument,
            source_type=source_type,
            receive_timestamp=receive_timestamp,
            monotonic_timestamp=now_mono,
            version=version,
        )
        quote = quote_state_from_mapping(payload, instrument=instrument, option=option)
        quote = _quote_with_freshness(quote, 0.0)
        token_key = _token_key(quote.identity.instrument_token)
        symbol_key = _symbol_key(quote.identity.tradingsymbol)
        if not token_key and not symbol_key:
            raise ValueError("QUOTE_STATE_IDENTITY_MISSING")
        with self._lock:
            if token_key:
                self._by_token[token_key] = quote
            if symbol_key:
                self._by_symbol[symbol_key] = quote
            self._publish_count += 1
            source = quote.source_type.value
            self._source_publish_count[source] = self._source_publish_count.get(source, 0) + 1
            self._last_publish_monotonic = now_mono
            self._evict_if_needed()
            subscribers = tuple(self._subscribers)
        for callback in subscribers:
            try:
                callback(quote)
            except Exception:
                # Quote ingestion is the source of truth; listeners must not block it.
                continue
        return quote

    def publish_many(
        self,
        rows: Iterable[Mapping[str, Any]],
        *,
        instrument: str = "",
        option: bool = False,
        source_type: str | MarketDataSourceType = MarketDataSourceType.WEBSOCKET,
    ) -> tuple[QuoteState, ...]:
        published: list[QuoteState] = []
        for row in rows or ():
            try:
                published.append(self.publish_quote(row, instrument=instrument, option=option, source_type=source_type))
            except ValueError:
                continue
        return tuple(published)

    def read_by_token(self, instrument_token: Any, *, now_monotonic: float | None = None) -> QuoteState | None:
        key = _token_key(instrument_token)
        with self._lock:
            self._read_count += 1
            quote = self._by_token.get(key)
        return self._read_result(quote, now_monotonic)

    def read_by_symbol(self, tradingsymbol: str, *, now_monotonic: float | None = None) -> QuoteState | None:
        key = _symbol_key(tradingsymbol)
        with self._lock:
            self._read_count += 1
            quote = self._by_symbol.get(key)
        return self._read_result(quote, now_monotonic)

    def read_selected_legs(
        self,
        tradingsymbols: Iterable[str],
        *,
        now_monotonic: float | None = None,
        current_decision: bool = True,
    ) -> dict[str, SelectedLegExecutableState]:
        out: dict[str, SelectedLegExecutableState] = {}
        max_age = 0.0
        last_source = "NONE"
        started = time.perf_counter()
        for symbol in tradingsymbols or ():
            quote = self.read_by_symbol(symbol, now_monotonic=now_monotonic)
            if quote is None:
                continue
            eligible = (not current_decision) or quote.source_type.value in self.current_decision_sources
            leg = _selected_leg_from_quote(
                quote,
                freshness_limit_ms=self.freshness_limit_ms,
                now_monotonic=now_monotonic,
                source_trade_eligible=eligible,
            )
            out[quote.identity.tradingsymbol] = leg
            max_age = max(max_age, float(leg.freshness_age_ms or 0.0))
            last_source = quote.source_type.value
        with self._lock:
            self._last_read_elapsed_ms = round((time.perf_counter() - started) * 1000.0, 3)
            self._last_selected_bid_ask_age_ms = round(max_age, 3) if out else 999999000.0
            self._last_selected_depth_age_ms = round(max_age, 3) if out else 999999000.0
            self._last_quote_state_source = last_source
            self._current_decision_waited_for_quote_repair = False
        return out

    def build_contract(
        self,
        *,
        symbol: str,
        underlying_tradingsymbol: str = "",
        underlying_token: Any = "",
        option_tradingsymbols: Sequence[str] = (),
        selected_tradingsymbols: Sequence[str] = (),
        now_monotonic: float | None = None,
        current_decision: bool = True,
    ) -> LiveDataAdapterContract:
        underlying = self.read_by_token(underlying_token, now_monotonic=now_monotonic) if underlying_token not in (None, "") else None
        if underlying is None and underlying_tradingsymbol:
            underlying = self.read_by_symbol(underlying_tradingsymbol, now_monotonic=now_monotonic)
        option_quotes: dict[str, OptionQuoteState] = {}
        for tradingsymbol in option_tradingsymbols or ():
            quote = self.read_by_symbol(tradingsymbol, now_monotonic=now_monotonic)
            if quote is not None:
                option_quotes[quote.identity.tradingsymbol] = _as_option_quote(quote)
        selected = self.read_selected_legs(selected_tradingsymbols, now_monotonic=now_monotonic, current_decision=current_decision)
        reasons: list[str] = []
        underlying_required = bool(underlying_token not in (None, "") or underlying_tradingsymbol)
        if underlying_required and underlying is None:
            reasons.append("UNDERLYING_QUOTE_MISSING")
        if underlying is not None:
            underlying_age = _quote_age_ms(underlying, now_monotonic)
            if underlying_age > self.freshness_limit_ms:
                reasons.append("UNDERLYING_QUOTE_STALE")
            if current_decision and underlying.source_type.value not in self.current_decision_sources:
                reasons.append("UNDERLYING_QUOTE_SOURCE_NOT_CURRENT_DECISION_ELIGIBLE")
        selected_tuple = tuple(selected_tradingsymbols or ())
        missing_selected = [sym for sym in selected_tuple if _symbol_key(sym) not in {_symbol_key(k) for k in selected.keys()}]
        if selected_tuple and missing_selected:
            reasons.append("SELECTED_LEG_QUOTE_MISSING")
        for leg in selected.values():
            reasons.extend(leg.reason_codes)
        repair_results = self._queue_selected_leg_repairs(
            symbol=str(symbol or "").upper(),
            selected_tradingsymbols=selected_tuple,
            missing_selected=tuple(missing_selected),
            selected_legs=selected,
            reasons=reasons,
            current_decision=current_decision,
        )
        selected_missing = bool(selected_tuple and missing_selected)
        readiness = "READY" if selected and not selected_missing and all(leg.executable for leg in selected.values()) and not any(str(r).endswith("_MISSING") or str(r).endswith("_STALE") or "NOT_CURRENT_DECISION_ELIGIBLE" in str(r) for r in reasons) else "BLOCK"
        return LiveDataAdapterContract(
            symbol=str(symbol or "").upper(),
            underlying_quote=_as_underlying_quote(underlying) if underlying else None,
            option_quotes=option_quotes,
            selected_legs=selected,
            option_chain_coverage=None,
            repair_requests=repair_results,
            source_versions={
                "quote_state_store": self.version,
                "quote": ",".join(q.raw_version for q in option_quotes.values() if q.raw_version),
            },
            data_quality_reason_codes=tuple(dict.fromkeys(reasons)),
            readiness_state=readiness,
        )

    @property
    def version(self) -> str:
        with self._lock:
            return f"quote_state_store:v1:published={self._publish_count}:last={round(self._last_publish_monotonic, 6)}"

    def metrics(self) -> dict[str, Any]:
        with self._lock:
            return {
                "schema_version": "quote_state_store_metrics.v1",
                "quote_state_records": len(self._by_token) + len(self._by_symbol),
                "quote_state_publish_count": self._publish_count,
                "quote_state_update_count": self._publish_count,
                "quote_state_read_count": self._read_count,
                "quote_state_read_hit_count": self._read_hit_count,
                "quote_state_read_miss_count": self._read_miss_count,
                "quote_state_stale_read_count": self._stale_read_count,
                "quote_state_source_publish_count": dict(self._source_publish_count),
                "quote_store_read_ms": self._last_read_elapsed_ms,
                "selected_leg_bid_ask_age_ms": self._last_selected_bid_ask_age_ms,
                "selected_leg_depth_age_ms": self._last_selected_depth_age_ms,
                "quote_state_source": self._last_quote_state_source,
                "scan_time_kite_quote_calls": 0,
                "current_decision_waited_for_quote_repair": self._current_decision_waited_for_quote_repair,
                "selected_leg_quote_repair_requests": dict(self._last_repair_requests),
                "hot_path_read_contract": "MEMORY_ONLY_QUOTE_STATE_READ",
                "current_decision_allowed_sources": sorted(self.current_decision_sources),
            }

    def _queue_selected_leg_repairs(
        self,
        *,
        symbol: str,
        selected_tradingsymbols: tuple[str, ...],
        missing_selected: tuple[str, ...],
        selected_legs: Mapping[str, SelectedLegExecutableState],
        reasons: list[str],
        current_decision: bool,
    ) -> dict[str, Any]:
        """Queue P1 selected-leg quote/depth repairs for future decisions only.

        The current decision never waits for this scheduler.  The result is
        written into the immutable decision contract so reports can prove
        repair_queued/current_decision_waited_for_quote_repair semantics.
        """
        should_repair = bool(current_decision and selected_tradingsymbols and (missing_selected or any(not leg.executable for leg in selected_legs.values())))
        out = {
            "repair_queued": False,
            "current_decision_waited_for_quote_repair": False,
            "repair_kind": "SELECTED_LEG_QUOTE_DEPTH",
            "priority": "P1_SELECTED_LEG_QUOTE_DEPTH",
            "results": [],
        }
        if not should_repair:
            with self._lock:
                self._last_repair_requests = out
                self._current_decision_waited_for_quote_repair = False
            return out
        scheduler = self._repair_scheduler
        targets = list(dict.fromkeys([*missing_selected, *[k for k, leg in selected_legs.items() if not leg.executable]]))
        if scheduler is None or not hasattr(scheduler, "submit_repair"):
            out["reason"] = "API_REPAIR_SCHEDULER_NOT_ATTACHED"
            reasons.append("DATA_NOT_READY_REPAIR_QUEUED:NO_SCHEDULER_ATTACHED")
            with self._lock:
                self._last_repair_requests = out
                self._current_decision_waited_for_quote_repair = False
            return out
        results = []
        for tradingsymbol in targets:
            try:
                result = scheduler.submit_repair(
                    repair_kind="SELECTED_LEG_QUOTE_DEPTH",
                    dedupe_key=f"SELECTED_LEG_QUOTE_DEPTH:{symbol}:{_symbol_key(tradingsymbol)}",
                    payload={
                        "symbol": symbol,
                        "tradingsymbol": tradingsymbol,
                        "reason_codes": list(dict.fromkeys(reasons)),
                        "current_decision_waits_for_repair": False,
                    },
                )
                payload = result.to_dict() if hasattr(result, "to_dict") else dict(result or {})
                results.append(payload)
                if bool(payload.get("accepted")):
                    out["repair_queued"] = True
            except Exception as exc:
                results.append({"accepted": False, "reason": f"REPAIR_SUBMIT_FAILED:{exc!r}", "dedupe_key": f"SELECTED_LEG_QUOTE_DEPTH:{symbol}:{_symbol_key(tradingsymbol)}"})
        out["results"] = results
        if out["repair_queued"]:
            reasons.append("DATA_NOT_READY_REPAIR_QUEUED:SELECTED_LEG_QUOTE_DEPTH")
        with self._lock:
            self._last_repair_requests = out
            self._current_decision_waited_for_quote_repair = False
        return out

    def _read_result(self, quote: QuoteState | None, now_monotonic: float | None) -> QuoteState | None:
        if quote is None:
            with self._lock:
                self._read_miss_count += 1
            return None
        age_ms = _quote_age_ms(quote, now_monotonic)
        with self._lock:
            self._read_hit_count += 1
            if age_ms > self.freshness_limit_ms:
                self._stale_read_count += 1
        return _quote_with_freshness(quote, age_ms)

    def _evict_if_needed(self) -> None:
        if len(self._by_token) <= self.max_records and len(self._by_symbol) <= self.max_records:
            return
        token_items = list(self._by_token.items())[-self.max_records :]
        symbol_items = list(self._by_symbol.items())[-self.max_records :]
        self._by_token = dict(token_items)
        self._by_symbol = dict(symbol_items)


def live_data_adapter_contract_from_option_rows(
    *,
    symbol: str,
    option_rows: list[Mapping[str, Any]],
    market_row: Mapping[str, Any] | None = None,
    expiry: str = "",
    source_type: str | MarketDataSourceType = MarketDataSourceType.UNKNOWN,
) -> LiveDataAdapterContract:
    rows = [dict(row or {}) for row in (option_rows or [])]
    source = source_type if isinstance(source_type, MarketDataSourceType) else _source_type(source_type)
    market = dict(market_row or {})
    underlying_quote = quote_state_from_mapping(
        {
            "instrument": symbol,
            "ltp": _first(market, "spot_price", "ltp", "last_price", "price"),
            "exchange_timestamp": _first(market, "exchange_timestamp", "timestamp", "quote_timestamp"),
            "receive_timestamp": _first(market, "receive_timestamp", "received_at"),
            "source_type": source.value,
            "version": _first(market, "version", "snapshot_id", "quote_key"),
        },
        instrument=symbol,
        option=False,
    )
    option_quotes: dict[str, OptionQuoteState] = {}
    selected_legs: dict[str, SelectedLegExecutableState] = {}
    reason_codes: list[str] = []
    selected_rows = [
        row for row in rows
        if str(row.get("selection_role") or row.get("row_role") or "").upper() in {"SELECTED", "ATM", "CANDIDATE"}
    ]
    if not selected_rows:
        selected_rows = rows[:2]
    for row in rows:
        for side in ("ce", "pe"):
            quote = _option_quote_from_row(symbol=symbol, row=row, side=side, source=source)
            if quote is None:
                continue
            key = quote.identity.tradingsymbol or f"{symbol}:{quote.identity.strike}:{side.upper()}"
            option_quotes[key] = quote
    for row in selected_rows[:4]:
        for side in ("ce", "pe"):
            quote = _option_quote_from_row(symbol=symbol, row=row, side=side, source=source)
            if quote is None:
                continue
            key = quote.identity.tradingsymbol or f"{symbol}:{quote.identity.strike}:{side.upper()}"
            status = "EXECUTABLE" if quote.executable_safe else "BLOCK"
            leg_reasons = list(quote.data_quality_reason_codes)
            if status != "EXECUTABLE":
                leg_reasons.append(f"{side.upper()}_SELECTED_LEG_NOT_EXECUTABLE_BID_ASK_DEPTH")
            selected_legs[key] = SelectedLegExecutableState(
                leg_key=key,
                identity=quote.identity,
                side=side.upper(),
                bid=quote.bid,
                ask=quote.ask,
                bid_qty=quote.bid_qty,
                ask_qty=quote.ask_qty,
                freshness_age_ms=quote.freshness_age_ms,
                source_type=quote.source_type,
                quote_invariants=quote.quote_invariants or QuoteInvariantFlags(False, False, False, False),
                depth_invariants=quote.depth_invariants or DepthInvariantFlags(False, False, False, False),
                status=status,
                reason_codes=tuple(dict.fromkeys(leg_reasons)),
            )
            reason_codes.extend(leg_reasons)
    strikes = sorted({_float_or_none(row.get("strike") or row.get("strike_price")) for row in rows if _float_or_none(row.get("strike") or row.get("strike_price")) is not None})
    spot = _float_or_none(_first(market, "spot_price", "ltp", "last_price", "price"))
    selected_atm = _nearest(strikes, spot)
    spacing = _strike_spacing(strikes)
    coverage = OptionChainCoverageState(
        instrument=symbol,
        expiry=expiry or str(_first(rows[0], "expiry", default="") if rows else ""),
        strikes_expected=len(strikes),
        strikes_available=len(strikes),
        ce_symbols_available=sum(1 for row in rows if row.get("ce_tradingsymbol") or row.get("ce_instrument_token")),
        pe_symbols_available=sum(1 for row in rows if row.get("pe_tradingsymbol") or row.get("pe_instrument_token")),
        selected_atm=selected_atm,
        strike_spacing=spacing,
        source_type=source,
        exchange_timestamp=str(_first(market, "exchange_timestamp", "timestamp", "quote_timestamp", default="")),
        receive_timestamp=str(_first(market, "receive_timestamp", "received_at", default="")),
        monotonic_timestamp=float(market.get("monotonic_timestamp") or market.get("received_monotonic") or 0.0),
        freshness_age_ms=_float_or_none(_first(market, "freshness_age_ms", "quote_age_ms", default=0.0)),
        coverage_status="OK" if rows and strikes else "NO_CHAIN_DATA",
        reason_codes=tuple(["NO_OPTION_ROWS"] if not rows else []),
        version=str(_first(market, "version", "snapshot_id", "quote_key", default="")),
    )
    if not rows:
        reason_codes.append("NO_OPTION_ROWS")
    if not selected_legs:
        reason_codes.append("SELECTED_LEG_EVIDENCE_MISSING")
    readiness = "READY" if selected_legs and all(leg.executable for leg in selected_legs.values()) else "BLOCK"
    return LiveDataAdapterContract(
        symbol=symbol,
        underlying_quote=underlying_quote,
        option_quotes=option_quotes,
        selected_legs=selected_legs,
        option_chain_coverage=coverage,
        source_versions={
            "quote": str(_first(market, "quote_key", "snapshot_id", "version", default="")),
            "option_chain": f"{expiry}:{len(rows)}:{len(option_quotes)}",
        },
        data_quality_reason_codes=tuple(dict.fromkeys(reason_codes)),
        readiness_state=readiness,
    )


def quote_state_from_mapping(row: Mapping[str, Any], *, instrument: str = "", option: bool = False) -> QuoteState:
    bid = _float_or_none(_first(row, "bid", "best_bid", "buy_price", "depth_buy_price"))
    ask = _float_or_none(_first(row, "ask", "best_ask", "sell_price", "depth_sell_price"))
    ltp = _float_or_none(_first(row, "ltp", "last_price", "price"))
    bid_qty = _int_or_none(_first(row, "bid_qty", "best_bid_qty", "buy_qty", "depth_buy_qty"))
    ask_qty = _int_or_none(_first(row, "ask_qty", "best_ask_qty", "sell_qty", "depth_sell_qty"))
    depth_buy_levels = tuple(dict(x) for x in (row.get("depth_buy_levels") or ()))
    depth_sell_levels = tuple(dict(x) for x in (row.get("depth_sell_levels") or ()))
    identity = InstrumentIdentity(
        instrument=str(row.get("instrument") or row.get("symbol") or row.get("underlying") or instrument or ""),
        exchange=str(row.get("exchange") or ""),
        tradingsymbol=str(row.get("tradingsymbol") or row.get("trading_symbol") or ""),
        instrument_token=row.get("instrument_token") or row.get("token") or "",
        expiry=str(row.get("expiry") or ""),
        strike=_float_or_none(row.get("strike") or row.get("strike_price")),
        option_type=str(row.get("option_type") or row.get("right") or row.get("ce_pe") or ""),
        lot_size=_int_or_none(row.get("lot_size")),
        tick_size=_float_or_none(row.get("tick_size")),
    )
    quote_flags = QuoteInvariantFlags(
        has_ltp=ltp is not None,
        has_bid=bid is not None and bid > 0,
        has_ask=ask is not None and ask > 0,
        bid_lte_ask=bool(bid is not None and ask is not None and bid <= ask),
        ltp_not_used_as_bid=not _same_price(ltp, bid),
        ltp_not_used_as_ask=not _same_price(ltp, ask),
        exchange_timestamp_present=bool(row.get("exchange_timestamp") or row.get("quote_timestamp") or row.get("timestamp")),
        receive_timestamp_present=bool(row.get("receive_timestamp") or row.get("received_at") or row.get("quote_received_at")),
    )
    depth_flags = DepthInvariantFlags(
        buy_depth_present=bid is not None,
        sell_depth_present=ask is not None,
        best_bid_qty_positive=bool(bid_qty is not None and bid_qty > 0),
        best_ask_qty_positive=bool(ask_qty is not None and ask_qty > 0),
        depth_not_synthesized_from_ltp=not (_same_price(ltp, bid) or _same_price(ltp, ask)),
    )
    cls = OptionQuoteState if option else UnderlyingQuoteState
    return cls(
        identity=identity,
        ltp=ltp,
        bid=bid,
        ask=ask,
        bid_qty=bid_qty,
        ask_qty=ask_qty,
        depth_buy_levels=depth_buy_levels,
        depth_sell_levels=depth_sell_levels,
        exchange_timestamp=str(row.get("exchange_timestamp") or row.get("quote_timestamp") or row.get("timestamp") or ""),
        receive_timestamp=str(row.get("receive_timestamp") or row.get("received_at") or row.get("quote_received_at") or ""),
        monotonic_timestamp=float(row.get("monotonic_timestamp") or row.get("received_monotonic") or 0.0),
        source_type=_source_type(row.get("source_type") or row.get("source")),
        freshness_age_ms=_float_or_none(row.get("freshness_age_ms") or row.get("quote_age_ms")),
        quote_invariants=quote_flags,
        depth_invariants=depth_flags,
        data_quality_reason_codes=tuple(_reason_codes(row)),
        raw_version=str(row.get("version") or row.get("state_version") or ""),
    )


def _normalize_quote_payload(
    row: Mapping[str, Any],
    *,
    instrument: str,
    source_type: str | MarketDataSourceType,
    receive_timestamp: str | None,
    monotonic_timestamp: float,
    version: str | None,
) -> dict[str, Any]:
    raw = dict(row or {})
    depth = QuoteDepthParser.parse(raw)
    received = receive_timestamp or str(_first(raw, "receive_timestamp", "received_at", "quote_received_at", default=""))
    if not received:
        received = datetime.now().isoformat(timespec="milliseconds")
    exchange_ts = str(_first(raw, "exchange_timestamp", "timestamp", "last_trade_time", "quote_timestamp", default=""))
    token = _first(raw, "instrument_token", "token", default="")
    tradingsymbol = str(_first(raw, "tradingsymbol", "trading_symbol", "symbol", default=""))
    source = source_type if isinstance(source_type, MarketDataSourceType) else _source_type(source_type)
    reasons = list(_reason_codes(raw))
    if depth.status != "OK":
        reasons.append(depth.missing_reason or f"DEPTH_{depth.status}")
    return {
        "instrument": raw.get("instrument") or raw.get("underlying") or instrument,
        "exchange": raw.get("exchange") or "",
        "tradingsymbol": tradingsymbol,
        "instrument_token": token,
        "expiry": raw.get("expiry") or "",
        "strike": raw.get("strike") or raw.get("strike_price"),
        "option_type": raw.get("option_type") or raw.get("right") or raw.get("ce_pe") or _infer_option_type(tradingsymbol),
        "lot_size": raw.get("lot_size"),
        "tick_size": raw.get("tick_size"),
        "ltp": _first(raw, "ltp", "last_price", "last_traded_price", default=None),
        "bid": depth.best_bid,
        "ask": depth.best_ask,
        "bid_qty": depth.bid_qty,
        "ask_qty": depth.ask_qty,
        "depth_buy_levels": tuple(level.to_dict() for level in depth.buy_levels),
        "depth_sell_levels": tuple(level.to_dict() for level in depth.sell_levels),
        "exchange_timestamp": exchange_ts,
        "receive_timestamp": received,
        "monotonic_timestamp": monotonic_timestamp,
        "source_type": source.value,
        "quote_age_ms": 0.0,
        "version": version or str(_first(raw, "version", "state_version", default="")) or _quote_version(token, tradingsymbol, monotonic_timestamp),
        "reason_codes": tuple(dict.fromkeys(reasons)),
    }


def _selected_leg_from_quote(
    quote: QuoteState,
    *,
    freshness_limit_ms: float,
    now_monotonic: float | None,
    source_trade_eligible: bool = True,
) -> SelectedLegExecutableState:
    age_ms = _quote_age_ms(quote, now_monotonic)
    reasons = list(quote.data_quality_reason_codes)
    status = "EXECUTABLE" if quote.executable_safe else "BLOCK"
    if age_ms > freshness_limit_ms:
        status = "BLOCK"
        reasons.append("SELECTED_LEG_FRESHNESS_STALE")
    if not source_trade_eligible:
        status = "BLOCK"
        reasons.append("SELECTED_LEG_SOURCE_NOT_CURRENT_DECISION_ELIGIBLE")
    if status != "EXECUTABLE" and not reasons:
        reasons.append("SELECTED_LEG_NOT_EXECUTABLE_BID_ASK_DEPTH")
    return SelectedLegExecutableState(
        leg_key=quote.identity.tradingsymbol or str(quote.identity.instrument_token),
        identity=quote.identity,
        side=quote.identity.option_type or _infer_option_type(quote.identity.tradingsymbol),
        bid=quote.bid,
        ask=quote.ask,
        bid_qty=quote.bid_qty,
        ask_qty=quote.ask_qty,
        depth_buy_levels=tuple(dict(x) for x in (quote.depth_buy_levels or ())),
        depth_sell_levels=tuple(dict(x) for x in (quote.depth_sell_levels or ())),
        freshness_age_ms=round(age_ms, 3),
        source_type=quote.source_type,
        quote_invariants=quote.quote_invariants or QuoteInvariantFlags(False, False, False, False),
        depth_invariants=quote.depth_invariants or DepthInvariantFlags(False, False, False, False),
        status=status,
        reason_codes=tuple(dict.fromkeys(reasons)),
    )


def _quote_age_ms(quote: QuoteState, now_monotonic: float | None) -> float:
    now = time.monotonic() if now_monotonic is None else float(now_monotonic)
    if quote.monotonic_timestamp > 0:
        return max(0.0, (now - quote.monotonic_timestamp) * 1000.0)
    return float(quote.freshness_age_ms or 0.0)


def _quote_with_freshness(quote: QuoteState, age_ms: float) -> QuoteState:
    cls = OptionQuoteState if isinstance(quote, OptionQuoteState) else UnderlyingQuoteState
    return cls(
        identity=quote.identity,
        ltp=quote.ltp,
        bid=quote.bid,
        ask=quote.ask,
        bid_qty=quote.bid_qty,
        ask_qty=quote.ask_qty,
        depth_buy_levels=tuple(dict(x) for x in (quote.depth_buy_levels or ())),
        depth_sell_levels=tuple(dict(x) for x in (quote.depth_sell_levels or ())),
        exchange_timestamp=quote.exchange_timestamp,
        receive_timestamp=quote.receive_timestamp,
        monotonic_timestamp=quote.monotonic_timestamp,
        source_type=quote.source_type,
        freshness_age_ms=round(float(age_ms or 0.0), 3),
        quote_invariants=quote.quote_invariants,
        depth_invariants=quote.depth_invariants,
        data_quality_reason_codes=quote.data_quality_reason_codes,
        raw_version=quote.raw_version,
    )


def _as_option_quote(quote: QuoteState) -> OptionQuoteState:
    if isinstance(quote, OptionQuoteState):
        return quote
    return OptionQuoteState(**quote.__dict__)


def _as_underlying_quote(quote: QuoteState) -> UnderlyingQuoteState:
    if isinstance(quote, UnderlyingQuoteState):
        return quote
    return UnderlyingQuoteState(**quote.__dict__)


def _token_key(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        return str(int(float(text)))
    except Exception:
        return text


def _symbol_key(value: Any) -> str:
    return str(value or "").strip().upper()


def _quote_version(token: Any, tradingsymbol: str, monotonic_timestamp: float) -> str:
    key = _token_key(token) or _symbol_key(tradingsymbol) or "UNKNOWN"
    return f"quote:{key}:{round(float(monotonic_timestamp or 0.0), 6)}"


def _infer_option_type(tradingsymbol: str) -> str:
    text = str(tradingsymbol or "").upper()
    if text.endswith("CE"):
        return "CE"
    if text.endswith("PE"):
        return "PE"
    return ""


def _option_quote_from_row(*, symbol: str, row: Mapping[str, Any], side: str, source: MarketDataSourceType) -> OptionQuoteState | None:
    side = side.lower()
    tradingsymbol = row.get(f"{side}_tradingsymbol") or row.get(f"{side}_trading_symbol")
    token = row.get(f"{side}_instrument_token") or row.get(f"{side}_token")
    ltp = row.get(f"{side}_ltp")
    bid = row.get(f"{side}_bid")
    ask = row.get(f"{side}_ask")
    if not any(value not in (None, "", "None", "null") for value in (tradingsymbol, token, ltp, bid, ask)):
        return None
    age_seconds = _float_or_none(row.get(f"{side}_quote_freshness"))
    payload = {
        "instrument": symbol,
        "tradingsymbol": tradingsymbol or "",
        "instrument_token": token or "",
        "expiry": row.get("expiry") or "",
        "strike": row.get("strike") or row.get("strike_price"),
        "option_type": side.upper(),
        "ltp": ltp,
        "bid": bid,
        "ask": ask,
        "bid_qty": row.get(f"{side}_bid_qty"),
        "ask_qty": row.get(f"{side}_ask_qty"),
        "exchange_timestamp": row.get(f"{side}_exchange_timestamp") or row.get("exchange_timestamp") or row.get("timestamp"),
        "receive_timestamp": row.get(f"{side}_receive_timestamp") or row.get("receive_timestamp") or row.get("received_at"),
        "source_type": source.value,
        "quote_age_ms": (age_seconds * 1000.0) if age_seconds is not None else row.get(f"{side}_quote_age_ms"),
        "version": row.get(f"{side}_version") or row.get("version") or row.get("snapshot_id") or "",
    }
    return quote_state_from_mapping(payload, instrument=symbol, option=True)  # type: ignore[return-value]


def _first(row: Mapping[str, Any], *keys: str, default: Any = None) -> Any:
    for key in keys:
        value = row.get(key)
        if value not in (None, "", "None", "null"):
            return value
    return default


def _float_or_none(value: Any) -> Optional[float]:
    try:
        if value in (None, "", "None", "null"):
            return None
        return float(value)
    except Exception:
        return None


def _int_or_none(value: Any) -> Optional[int]:
    try:
        if value in (None, "", "None", "null"):
            return None
        return int(float(value))
    except Exception:
        return None


def _same_price(a: float | None, b: float | None) -> bool:
    if a is None or b is None:
        return False
    return abs(float(a) - float(b)) <= 1e-9


def _nearest(values: list[float], target: float | None) -> float | None:
    if not values or target is None:
        return None
    return min(values, key=lambda value: abs(float(value) - float(target)))


def _strike_spacing(values: list[float]) -> float | None:
    if len(values) < 2:
        return None
    diffs = sorted({round(abs(float(b) - float(a)), 6) for a, b in zip(values, values[1:]) if abs(float(b) - float(a)) > 0})
    return diffs[0] if diffs else None


def _source_type(value: Any) -> MarketDataSourceType:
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


def _reason_codes(row: Mapping[str, Any]) -> list[str]:
    out: list[str] = []
    for key in ("reason_code", "reason_codes", "data_quality_reason_codes", "reason", "status"):
        value = row.get(key)
        if isinstance(value, (list, tuple, set)):
            out.extend(str(x) for x in value if x not in (None, ""))
        elif value not in (None, "", "None", "null"):
            out.extend(part.strip() for part in str(value).replace("|", ",").split(",") if part.strip())
    return list(dict.fromkeys(out))
