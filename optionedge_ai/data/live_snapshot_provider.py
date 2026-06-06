from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo
from typing import Any, Dict, List, Tuple
import json
import threading
import time

from optionedge_ai.contracts.models import MarketSnapshot
from optionedge_ai.options_intelligence import LiveOptionChainDataTruthEngine
from optionedge_ai.data.quote_depth_parser import QuoteDepthParser


@dataclass(frozen=True)
class DataQualityReport:
    approved: bool
    source: str
    feed_age_seconds: float
    missing_fields: List[str] = field(default_factory=list)
    stale_symbols: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    fatal: List[str] = field(default_factory=list)
    stage_timings_ms: Dict[str, float] = field(default_factory=dict)
    diagnostics: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class LiveSnapshotBundle:
    market: MarketSnapshot
    option_rows: List[Dict[str, Any]]
    expiry: str
    source: str
    data_quality: DataQualityReport
    mtf: Dict[str, List[Dict[str, Any]]] = field(default_factory=dict)


@dataclass(frozen=True)
class OptionStaticTemplateKey:
    """Stable cache key for immutable option-contract metadata.

    The key intentionally excludes spot/ltp/live quote values.  Spot is used
    only to select the ATM window from the cached expiry ladder.
    """

    symbol: str
    trading_date: str
    expiry: str
    strike_config: str
    instrument_master_version: str
    config_fingerprint: str


@dataclass(frozen=True)
class OptionStaticContract:
    strike: float
    side: str
    tradingsymbol: str
    instrument_token: Any
    lot_size: Any
    exchange: str
    expiry: str


@dataclass(frozen=True)
class OptionStaticTemplateResult:
    key: OptionStaticTemplateKey
    contracts: Tuple[OptionStaticContract, ...]
    cache_hit: bool
    miss_reason: str
    invalidation_reason: str


@dataclass(frozen=True)
class LiveQuoteOverlay:
    ltp: float
    bid: float | None
    ask: float | None
    bid_qty: int | None
    ask_qty: int | None
    volume: float
    oi: float
    depth_status: str
    missing_depth_reason: str
    depth_buy_present: bool
    depth_sell_present: bool
    executable_spread: float | None
    spread_pct: float | None
    quote_missing: bool
    quote_missing_reason: str
    quote_timestamp: str
    quote_timestamp_source: str
    quote_received_at: str
    exchange_timestamp: str
    last_trade_time: str
    last_trade_age_seconds: float
    quote_age_seconds: float
    broker_quote_key: str


class LiveSnapshotProvider:
    """Strict live-market snapshot provider.

    Important production rule:
        PAPER mode != demo data.

    PAPER/SHADOW/RESTRICTED/LIVE all consume the same real Kite market-data
    pipeline. Only the execution layer changes behavior:
        - PAPER: virtual fills
        - SHADOW: no order placement, only decision/audit
        - RESTRICTED/LIVE: safety-gated broker execution

    This provider intentionally has NO sample/demo fallback. If Kite quotes,
    instrument master, option chain, or data quality are unavailable, it returns
    a rejected NO_DATA snapshot so the decision pipeline produces NO_TRADE.
    """

    LIVE_SOURCES = {"KITE", "AUTO"}

    def __init__(self, settings: Any, broker: Any | None = None) -> None:
        self.settings = settings
        self.broker = broker
        self.option_chain_truth = LiveOptionChainDataTruthEngine(settings)
        self._instrument_dict_cache_source_id = None
        self._instrument_dict_cache = None
        self._expiry_cache: Dict[tuple[str, int], str] = {}
        # v11_28_133: market hot-path historical MTF cache/cooldown.
        # This is real previously fetched Kite candle data only; no fake candles.
        self._mtf_cache: Dict[tuple[str, str, int], tuple[float, List[Dict[str, Any]]]] = {}
        self._mtf_failed_until: Dict[tuple[str, str, int], float] = {}
        self._snapshot_truth_cache: Dict[tuple[str, str, float], tuple[float, Any]] = {}
        # Legacy full live-row cache retained only for backward compatibility with
        # older diagnostics.  Phase 1 no longer uses it for the live snapshot
        # hot path because it mixed static contract metadata with live quote truth.
        self._raw_option_rows_cache: Dict[tuple[str, str, float], tuple[float, List[Dict[str, Any]]]] = {}
        self._option_static_template_cache: Dict[OptionStaticTemplateKey, Tuple[OptionStaticContract, ...]] = {}
        self._option_static_template_cache_meta: Dict[str, Any] = {
            "last_key": None,
            "last_invalidation_reason": "COLD_START",
        }
        self._snapshot_bundle_cache: Dict[tuple[str, str, str], tuple[float, LiveSnapshotBundle]] = {}
        self._snapshot_cache_lock = threading.Lock()
        self._mtf_lock = threading.Lock()
        self._mtf_background_inflight: set[tuple[str, str, int]] = set()

    def _setting_bool(self, key: str, default: bool = False) -> bool:
        try:
            return bool(self.settings.get(key, default))
        except Exception:
            return default

    def _market_tz(self) -> ZoneInfo:
        try:
            return ZoneInfo(str(self.settings.get("runtime.market_timezone", self.settings.get("app.timezone", "Asia/Kolkata")) or "Asia/Kolkata"))
        except Exception:
            return ZoneInfo("Asia/Kolkata")

    def _now_market_naive(self) -> datetime:
        return datetime.now(self._market_tz()).replace(tzinfo=None)

    def _parse_kite_time(self, value: Any) -> datetime | None:
        """Parse Kite timestamps into *market-local naive* datetimes.

        Kite REST ``quote`` commonly returns ``timestamp`` as a timezone-naive
        ``datetime`` in Indian market time.  Older code converted aware values to
        UTC-naive and then compared against ``datetime.now()`` (local naive),
        which can create false 5.5-hour stale readings on Indian systems.

        Root rule: all freshness age calculations in this provider use the same
        market-local naive time base.  Naive Kite datetimes are assumed to be
        exchange/local market time; aware datetimes are converted to market time
        and stripped for safe subtraction against ``datetime.now()`` on the
        trading host.
        """
        if value in (None, "", "None", "null"):
            return None
        try:
            if isinstance(value, datetime):
                dt = value
            else:
                text = str(value).strip().replace("Z", "+00:00")
                # Kite debug/export logs may serialize as "YYYY-mm-dd HH:MM:SS".
                dt = datetime.fromisoformat(text)
            if dt.tzinfo is not None:
                return dt.astimezone(self._market_tz()).replace(tzinfo=None)
            return dt
        except Exception:
            return None

    def _trusted_quote_timestamp(self, quote: Dict[str, Any] | None, received_at: datetime | None = None) -> Tuple[datetime | None, str]:
        """Return the timestamp that proves *quote snapshot* freshness.

        Kite option contracts may have an old ``last_trade_time`` when the option
        has not traded recently, even though the REST quote/depth snapshot was
        received right now.  Using ``last_trade_time`` as quote freshness wrongly
        marks valid bid/ask snapshots stale.  Therefore quote freshness prefers
        exchange/broker quote timestamps and then the local Kite REST response
        receipt time.  ``last_trade_time`` remains logged separately as trade
        recency, not quote recency, unless explicitly enabled for diagnostics.
        """
        q = quote or {}
        for field in ("timestamp", "exchange_timestamp", "quote_timestamp", "last_price_timestamp", "last_tick_at"):
            dt = self._parse_kite_time(q.get(field))
            if dt is not None:
                return dt, field
        if received_at is not None and q:
            return received_at.replace(tzinfo=None), "kite_rest_received_at"
        if self._setting_bool("data.allow_last_trade_time_as_quote_timestamp", False):
            dt = self._parse_kite_time(q.get("last_trade_time"))
            if dt is not None:
                return dt, "last_trade_time_degraded"
        return None, "missing"

    def get_snapshot(self, instrument: str, deadline_context: Any | None = None) -> LiveSnapshotBundle:
        if deadline_context is not None:
            deadline_context.check("live_snapshot_provider.get_snapshot")
        source = str(self.settings.get("data.source", "KITE")).upper()
        now = datetime.now()
        if source not in self.LIVE_SOURCES:
            return self._blocked(
                instrument,
                "CONFIG_BLOCKED",
                [f"Only real Kite market data is allowed. data.source={source} is not permitted."],
            )
        if self.broker is None or getattr(self.broker, "_kite", None) is None:
            return self._blocked(instrument, "KITE_UNAVAILABLE", ["Kite client unavailable. Set KITE_API_KEY and KITE_ACCESS_TOKEN."])
        if not getattr(self.broker, "instrument_master", None) or not self.broker.instrument_master.records:
            return self._blocked(
                instrument,
                "INSTRUMENT_MASTER_MISSING",
                ["Kite instrument master is empty. Run --refresh-instruments with valid credentials."],
            )
        try:
            cached = self._get_snapshot_cache_hit(instrument)
            if cached is not None:
                return cached
            if deadline_context is not None:
                deadline_context.check("live_snapshot_provider._from_kite")
            bundle = self._from_kite(instrument, deadline_context=deadline_context)
            self._store_snapshot_cache(instrument, bundle)
            return bundle
        except Exception as exc:  # fail-safe, never synthetic fallback
            return self._blocked(instrument, "KITE_ERROR", [repr(exc)])

    def _time_block(self, timings: Dict[str, float], key: str, started: float) -> None:
        try:
            timings[key] = round((time.perf_counter() - started) * 1000.0, 3)
        except Exception:
            pass

    def _snapshot_cache_key(self, instrument: str) -> tuple[str, str, str]:
        return (
            str(instrument or "").upper(),
            self._trading_date_key(),
            str(self.settings.get("data.source", "KITE") or "KITE").upper(),
        )

    def _snapshot_cache_ttl_ms(self) -> float:
        if not bool(self.settings.get("performance.live_snapshot_short_ttl_cache_enabled", True)):
            return 0.0
        configured = float(self.settings.get("performance.live_snapshot_cache_ttl_ms", 900) or 0.0)
        stale_ms = float(self.settings.get("risk.stale_feed_seconds", 5) or 5) * 1000.0
        return max(0.0, min(configured, stale_ms * 0.25, 1500.0))

    def _get_snapshot_cache_hit(self, instrument: str) -> LiveSnapshotBundle | None:
        ttl_ms = self._snapshot_cache_ttl_ms()
        if ttl_ms <= 0.0:
            return None
        key = self._snapshot_cache_key(instrument)
        now_perf = time.monotonic()
        with self._snapshot_cache_lock:
            cached = self._snapshot_bundle_cache.get(key)
            if not cached:
                return None
            stored_at, bundle = cached
            age_ms = (now_perf - float(stored_at)) * 1000.0
            if age_ms > ttl_ms:
                self._snapshot_bundle_cache.pop(key, None)
                return None
        return self._clone_snapshot_bundle_for_cache_hit(bundle, age_ms)

    def _store_snapshot_cache(self, instrument: str, bundle: LiveSnapshotBundle) -> None:
        if self._snapshot_cache_ttl_ms() <= 0.0:
            return
        cache_unsafe = bool(self.settings.get("performance.live_snapshot_cache_include_data_unsafe", False))
        if not cache_unsafe and not bool(getattr(getattr(bundle, "data_quality", None), "approved", False)):
            return
        key = self._snapshot_cache_key(instrument)
        with self._snapshot_cache_lock:
            self._snapshot_bundle_cache[key] = (time.monotonic(), bundle)
            max_entries = max(2, int(self.settings.get("performance.live_snapshot_cache_max_entries", 8) or 8))
            while len(self._snapshot_bundle_cache) > max_entries:
                oldest = min(self._snapshot_bundle_cache.items(), key=lambda item: item[1][0])[0]
                self._snapshot_bundle_cache.pop(oldest, None)

    def _clone_snapshot_bundle_for_cache_hit(self, bundle: LiveSnapshotBundle, age_ms: float) -> LiveSnapshotBundle:
        rows = [dict(row) for row in (getattr(bundle, "option_rows", []) or [])]
        mtf = {str(tf): [dict(c) for c in (candles or [])] for tf, candles in (getattr(bundle, "mtf", {}) or {}).items()}
        original_timings = dict((getattr(getattr(bundle, "data_quality", None), "stage_timings_ms", {}) or {}))
        cache_timings: Dict[str, float] = {
            "snapshot_provider.live_snapshot_cache_hit": 1.0,
            "snapshot_provider.live_snapshot_cache_return_ms": 0.0,
            "snapshot_provider.live_snapshot_total_ms": 0.0,
            "snapshot_provider.instrument_master_cache_hit": 1.0,
            "snapshot_provider.expiry_cache_hit": 1.0,
            "snapshot_provider.raw_option_rows_cache_hit": 1.0,
            "snapshot_provider.raw_option_rows_template_cache_hit": 1.0,
        }
        for key, value in original_timings.items():
            leaf = str(key).lower().split(".")[-1]
            if leaf.endswith(("_count", "_symbols", "_returned", "_missing", "_batches")):
                try:
                    cache_timings[str(key)] = float(value)
                except Exception:
                    continue
        market = getattr(bundle, "market", None)
        metadata = dict(getattr(market, "metadata", {}) or {})
        metadata["live_snapshot_cache_hit"] = True
        metadata["live_snapshot_cache_age_seconds"] = round(float(age_ms or 0.0) / 1000.0, 3)
        metadata["snapshot_stage_timings_ms"] = dict(cache_timings)
        cloned_market = replace(market, metadata=metadata) if market is not None else market
        dq = getattr(bundle, "data_quality", None)
        cloned_dq = replace(dq, stage_timings_ms=dict(cache_timings), diagnostics=dict(getattr(dq, "diagnostics", {}) or {})) if dq is not None else dq
        return LiveSnapshotBundle(cloned_market, rows, bundle.expiry, bundle.source, cloned_dq, mtf=mtf)

    def _kite_quote_with_timing(self, kite: Any, symbols: List[str], timings: Dict[str, float], key: str, timeout_seconds: float | None = None) -> Tuple[Dict[str, Dict[str, Any]], datetime, str]:
        started = time.perf_counter()
        symbol_count = len(symbols or [])
        progress = bool(self.settings.get("runtime.print_live_snapshot_stage_progress", True))
        timeout_seconds = float(timeout_seconds if timeout_seconds is not None else self.settings.get("broker.quote_timeout_seconds", self.settings.get("broker.api_timeout_seconds", 2)) or 2)
        timings[f"{key}_timeout_budget_ms"] = round(timeout_seconds * 1000.0, 3)
        if progress:
            try:
                print(json.dumps({
                    "status": "LIVE_SNAPSHOT_STAGE_STARTED",
                    "stage": key,
                    "symbol_count": symbol_count,
                    "timeout_seconds": timeout_seconds,
                    "timestamp": datetime.now().isoformat(),
                }, ensure_ascii=False), flush=True)
            except Exception:
                pass
        try:
            enforce_timeout = bool(self.settings.get("runtime.enforce_kite_quote_timeout", True))
            if enforce_timeout:
                executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix=f"oe-kite-quote-{key}")
                future = executor.submit(kite.quote, symbols)
                try:
                    result = future.result(timeout=timeout_seconds)
                except FutureTimeoutError:
                    received_at = self._now_market_naive()
                    self._time_block(timings, key, started)
                    timings[f"{key}_symbols"] = float(symbol_count)
                    timings[f"{key}_returned"] = 0.0
                    timings[f"{key}_timeout"] = 1.0
                    status = f"TIMEOUT:{timeout_seconds:.1f}s"
                    if progress:
                        print(json.dumps({
                            "status": "LIVE_SNAPSHOT_STAGE_TIMEOUT",
                            "stage": key,
                            "symbol_count": symbol_count,
                            "elapsed_ms": timings.get(key),
                            "reason": status,
                        }, ensure_ascii=False), flush=True)
                    executor.shutdown(wait=False, cancel_futures=True)
                    return {}, received_at, status
                finally:
                    try:
                        executor.shutdown(wait=False, cancel_futures=True)
                    except Exception:
                        pass
            else:
                result = kite.quote(symbols)
            received_at = self._now_market_naive()
            self._time_block(timings, key, started)
            timings[f"{key}_symbols"] = float(symbol_count)
            timings[f"{key}_returned"] = float(len(result or {}))
            if progress:
                try:
                    print(json.dumps({
                        "status": "LIVE_SNAPSHOT_STAGE_COMPLETED",
                        "stage": key,
                        "symbol_count": symbol_count,
                        "returned": len(result or {}),
                        "elapsed_ms": timings.get(key),
                    }, ensure_ascii=False), flush=True)
                except Exception:
                    pass
            return result or {}, received_at, "OK"
        except Exception as exc:
            received_at = self._now_market_naive()
            self._time_block(timings, key, started)
            timings[f"{key}_symbols"] = float(symbol_count)
            timings[f"{key}_returned"] = 0.0
            status = f"ERROR:{type(exc).__name__}:{exc}"
            if progress:
                try:
                    print(json.dumps({
                        "status": "LIVE_SNAPSHOT_STAGE_ERROR",
                        "stage": key,
                        "symbol_count": symbol_count,
                        "elapsed_ms": timings.get(key),
                        "reason": status,
                    }, ensure_ascii=False), flush=True)
                except Exception:
                    pass
            return {}, received_at, status

    def _stale_quote_diagnostics(self, rows: List[Dict[str, Any]], max_age: float) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for row in rows or []:
            for side in ("ce", "pe"):
                try:
                    raw_age = row.get(f"{side}_quote_freshness")
                    age = 999999.0 if raw_age in (None, "") else float(raw_age)
                except Exception:
                    age = 999999.0
                quote_missing = bool(row.get(f"{side}_quote_missing"))
                if age > max_age or quote_missing:
                    out.append({
                        "strike": row.get("strike"),
                        "side": side.upper(),
                        "tradingsymbol": row.get(f"{side}_tradingsymbol"),
                        "instrument_token": row.get(f"{side}_instrument_token"),
                        "age_seconds": round(age, 3) if age < 999999 else age,
                        "quote_timestamp": row.get(f"{side}_quote_timestamp"),
                        "quote_timestamp_source": row.get(f"{side}_quote_timestamp_source"),
                        "quote_received_at": row.get(f"{side}_quote_received_at"),
                        "exchange_timestamp": row.get(f"{side}_exchange_timestamp"),
                        "last_trade_time": row.get(f"{side}_last_trade_time"),
                        "quote_missing": quote_missing,
                        "reason": row.get(f"{side}_quote_missing_reason") or ("STALE_OR_MISSING_QUOTE_TIMESTAMP" if age > max_age else "QUOTE_MISSING"),
                    })
        return out[:30]

    def _from_kite(self, instrument: str, deadline_context: Any | None = None) -> LiveSnapshotBundle:
        timings: Dict[str, float] = {}
        total_started = time.perf_counter()
        kite = self.broker._kite
        master = self.broker.instrument_master
        t = time.perf_counter()
        records = getattr(master, "records", []) or []
        source_id = id(records)
        if self._instrument_dict_cache_source_id == source_id and self._instrument_dict_cache is not None:
            instruments = self._instrument_dict_cache
            timings["instrument_master_cache_hit"] = 1.0
        else:
            instruments = [getattr(r, "__dict__", r) for r in records]
            self._instrument_dict_cache = instruments
            self._instrument_dict_cache_source_id = source_id
            timings["instrument_master_cache_hit"] = 0.0
        index_symbol = self._index_symbol(instrument)
        quote_key = f"NSE:{index_symbol}"
        self._time_block(timings, "snapshot_provider.instrument_resolve_ms", t)

        quote_map, index_quote_received_at, index_status = self._kite_quote_with_timing(kite, [quote_key], timings, "index_quote_ms")
        q = quote_map.get(quote_key, {})
        ltp = float(q.get("last_price") or 0.0)
        now = self._now_market_naive()
        index_quote_dt, index_quote_source = self._trusted_quote_timestamp(q, index_quote_received_at if q else None)
        index_quote_age = self._quote_age_seconds(q, received_at=index_quote_received_at if q else None)
        market = MarketSnapshot(
            now,
            instrument,
            ltp,
            day_open=float(q.get("ohlc", {}).get("open") or ltp),
            day_high=float(q.get("ohlc", {}).get("high") or ltp),
            day_low=float(q.get("ohlc", {}).get("low") or ltp),
            volume_score=50,
            breadth_score=50,
            metadata={
                "quote_key": quote_key,
                "source": "KITE_QUOTE",
                "instrument_token": q.get("instrument_token"),
                "last_trade_time": self._quote_time_string(q.get("last_trade_time")),
                "exchange_timestamp": self._quote_time_string(q.get("exchange_timestamp")),
                "quote_received_at": self._quote_time_string(index_quote_received_at if q else None),
                "timestamp": self._quote_time_string(index_quote_dt),
                "quote_timestamp_source": index_quote_source,
                "quote_age_seconds": index_quote_age,
                "index_quote_status": index_status,
                "index_quote_returned": bool(q),
            },
        )
        t = time.perf_counter()
        expiry_key = (str(instrument).upper(), source_id)
        if expiry_key in self._expiry_cache:
            expiry = self._expiry_cache[expiry_key]
            timings["expiry_cache_hit"] = 1.0
        else:
            expiry = self._nearest_expiry(instruments, instrument)
            self._expiry_cache[expiry_key] = expiry
            timings["expiry_cache_hit"] = 0.0
        self._time_block(timings, "snapshot_provider.expiry_resolve_ms", t)
        expiry_universe = self._expiry_universe(instruments, instrument)
        market.metadata["available_expiries"] = list(expiry_universe)
        market.metadata["selected_expiry"] = expiry
        market.metadata["expiry_universe_source"] = "BROKER_INSTRUMENT_MASTER"
        market.metadata["expiry_universe_count"] = len(expiry_universe)
        t = time.perf_counter()
        raw_rows = self._build_rows_from_master_and_quote(kite, instruments, instrument, expiry, ltp, timings=timings)
        self._time_block(timings, "snapshot_provider.raw_option_rows_build_ms", t)
        t = time.perf_counter()
        persist_hot_path = bool(self.settings.get("performance.persist_option_truth_in_snapshot_hot_path", False))
        unified = self.option_chain_truth.build_from_raw_rows(
            instrument=instrument,
            expiry=expiry,
            spot=ltp,
            rows=raw_rows,
            source="KITE_UNIFIED_LIVE_OPTION_CHAIN",
            snapshot_id=f"OC-{instrument}-{datetime.now().strftime('%Y%m%d%H%M%S')}",
            persist=persist_hot_path,
        )
        timings["snapshot_provider.option_truth_persist_hot_path"] = 1.0 if persist_hot_path else 0.0
        self._time_block(timings, "snapshot_provider.unified_option_truth_build_ms", t)
        timings["snapshot_provider.truth_build_ms"] = timings.get("snapshot_provider.unified_option_truth_build_ms", 0.0)
        rows = unified.rows
        stale_seconds = self._snapshot_feed_age_seconds(index_quote_age, rows)
        max_age = float(self.settings.get("risk.stale_feed_seconds", 5))
        stale_diag = self._stale_quote_diagnostics(rows, max_age)
        t = time.perf_counter()
        dq = self._quality("KITE_UNIFIED_LIVE_OPTION_CHAIN", market, rows, stale_seconds=stale_seconds, gate=unified.gate, stage_timings_ms=timings, diagnostics={"stale_quote_rows": stale_diag})
        self._time_block(timings, "snapshot_provider.data_quality_gate_ms", t)
        self._time_block(timings, "snapshot_provider.live_snapshot_total_ms", total_started)
        market.metadata["unified_option_chain_data_truth"] = unified.summary
        market.metadata["option_chain_data_status"] = unified.data_status
        market.metadata["option_chain_gate_approved"] = unified.gate.approved
        market.metadata["option_chain_gate_reason"] = "; ".join(unified.gate.fatal or unified.gate.warnings)
        market.metadata["quote_truth_status"] = getattr(unified.gate, "quote_truth_status", "UNKNOWN")
        market.metadata["selected_leg_truth_status"] = getattr(unified.gate, "selected_leg_truth_status", "UNKNOWN")
        market.metadata["non_selected_row_truth_status"] = getattr(unified.gate, "non_selected_row_truth_status", "UNKNOWN")
        market.metadata["trade_eligible_data_truth"] = bool(getattr(unified.gate, "trade_eligible_data_truth", False))
        market.metadata["data_truth_blocking_layer"] = getattr(unified.gate, "data_truth_blocking_layer", "")
        market.metadata["data_truth_blocking_reason"] = getattr(unified.gate, "data_truth_blocking_reason", "")
        market.metadata["quote_truth_summary"] = dict(getattr(unified.gate, "quote_truth_summary", {}) or {})
        market.metadata["snapshot_stage_timings_ms"] = dict(timings)
        market.metadata["stale_quote_diagnostics"] = stale_diag
        market.metadata["stale_quote_diagnostic_count"] = len(stale_diag)

        # Market-time fast-fail guard: do not spend precious seconds/minutes on
        # historical candle/MTF downloads when the live option-chain truth has
        # already failed.  The decision pipeline will immediately return a
        # DATA_UNSAFE NO_TRADE and move to the next symbol.
        skip_mtf_when_unsafe = bool(self.settings.get("data.skip_mtf_when_data_unsafe", True))
        if skip_mtf_when_unsafe and not dq.approved:
            market.metadata["mtf_skipped"] = True
            market.metadata["mtf_skip_reason"] = "DATA_UNSAFE_FAST_FAIL"
            market.metadata["data_recovery_action"] = self._recovery_action_for_quality(dq)
            return LiveSnapshotBundle(market, rows, expiry, "KITE_UNIFIED_LIVE_OPTION_CHAIN", dq, mtf={})

        t = time.perf_counter()
        mtf = self._build_mtf_from_kite(kite, q, instrument, deadline_context=deadline_context)
        self._time_block(timings, "snapshot_provider.mtf_historical_fetch_ms", t)
        timings["snapshot_provider.mtf_fetch_ms"] = timings.get("snapshot_provider.mtf_historical_fetch_ms", 0.0)
        market.metadata["mtf_degraded"] = list(getattr(self, "_last_mtf_degraded", []) or [])
        timings["snapshot_provider.mtf_cache_hit_count"] = float(sum(1 for rows_ in (mtf or {}).values() if rows_))
        timings["snapshot_provider.mtf_cooldown_skip_count"] = float(len(market.metadata.get("mtf_degraded", []) or []))
        self._time_block(timings, "snapshot_provider.live_snapshot_total_ms", total_started)
        market.metadata["snapshot_stage_timings_ms"] = dict(timings)
        dq.stage_timings_ms.update(timings)
        return LiveSnapshotBundle(market, rows, expiry, "KITE_UNIFIED_LIVE_OPTION_CHAIN", dq, mtf=mtf)


    def _recovery_action_for_quality(self, dq: DataQualityReport) -> Dict[str, Any]:
        fatal_text = "; ".join(getattr(dq, "fatal", []) or [])
        if "Kite client unavailable" in fatal_text:
            action = "CHECK_KITE_CREDENTIALS_OR_SESSION"
        elif "Stale option quote rows" in fatal_text or "Feed stale" in fatal_text:
            action = "WAIT_FOR_FRESH_KITE_QUOTES_NEXT_CYCLE"
        elif "instrument master" in fatal_text.lower():
            action = "REFRESH_INSTRUMENT_MASTER"
        else:
            action = "BLOCK_AND_RETRY_NEXT_CYCLE"
        return {
            "action": action,
            "approved": False,
            "source": getattr(dq, "source", "UNKNOWN"),
            "feed_age_seconds": getattr(dq, "feed_age_seconds", 999999.0),
            "fatal": list(getattr(dq, "fatal", []) or []),
            "note": "Trading stays blocked for this symbol; heavy analysis is skipped and the next cycle will request a fresh Kite snapshot.",
        }

    def _quote_time_string(self, value: Any) -> str:
        if value in (None, "", "None", "null"):
            return ""
        if isinstance(value, datetime):
            return value.replace(tzinfo=None).isoformat()
        return str(value)

    def _quote_age_seconds(self, quote_or_time: Any, received_at: datetime | None = None) -> float:
        if isinstance(quote_or_time, dict):
            dt, _source = self._trusted_quote_timestamp(quote_or_time, received_at)
        else:
            dt = self._parse_kite_time(quote_or_time)
        if dt is None:
            return 999999.0
        try:
            return max(0.0, (self._now_market_naive() - dt.replace(tzinfo=None)).total_seconds())
        except Exception:
            return 999999.0

    def _snapshot_feed_age_seconds(self, index_quote_age: float, rows: List[Dict[str, Any]]) -> float:
        """Return snapshot age from valid quote freshness evidence.

        Missing quote evidence is handled by per-row stale diagnostics/gate fatal
        reasons.  The snapshot feed age should represent the freshest proven
        batch age and should not become 999999 just because one row was missing;
        otherwise the root diagnostic is hidden behind a generic feed-stale error.
        """
        ages: List[float] = []
        try:
            idx = float(index_quote_age or 999999.0)
            if idx < 999999.0:
                ages.append(idx)
        except Exception:
            pass
        required_ages: List[float] = []
        fallback_ages: List[float] = []
        for row in rows or []:
            for side in ("ce", "pe"):
                # Phase 2: non-selected excluded rows are not allowed to make the
                # whole feed globally stale.  Global feed age is based on index
                # quote + required executable/candidate quote evidence.
                relevance = str(row.get(f"{side}_quote_truth_relevance") or "").upper()
                excluded = bool(row.get(f"{side}_quote_truth_excluded"))
                val = row.get(f"{side}_quote_freshness")
                if val in (None, ""):
                    continue
                try:
                    age = float(val)
                except Exception:
                    continue
                if age >= 999999.0:
                    continue
                fallback_ages.append(age)
                if relevance in {"ATM_CANDIDATE", "SELECTED", "REQUIRED"} and not excluded:
                    required_ages.append(age)
        ages.extend(required_ages if required_ages else fallback_ages)
        return max(ages) if ages else 999999.0

    def _mtf_cache_key(self, token: Any, tf: str) -> tuple[str, str, int]:
        try:
            token_i = int(token)
        except Exception:
            token_i = 0
        return (str(token_i), str(tf).lower().strip(), int(self._now_market_naive().strftime("%Y%m%d")))

    def _normalize_mtf_candles(self, candles: List[Dict[str, Any]], max_candles: int) -> List[Dict[str, Any]]:
        normalized: List[Dict[str, Any]] = []
        for c in (candles or [])[-max(1, int(max_candles or 1)):]:
            try:
                normalized.append({
                    "date": str(c.get("date") or c.get("timestamp") or ""),
                    "open": float(c.get("open") or 0.0),
                    "high": float(c.get("high") or 0.0),
                    "low": float(c.get("low") or 0.0),
                    "close": float(c.get("close") or 0.0),
                    "volume": float(c.get("volume") or 0.0),
                })
            except Exception:
                continue
        return normalized

    def _submit_mtf_background_refresh(
        self,
        *,
        kite: Any,
        token: Any,
        from_dt: Any,
        to_dt: Any,
        interval: str,
        instrument: str,
        tf: str,
        key: tuple[str, str, int],
        cache_ttl: float,
        failure_cooldown: float,
        min_candles: int,
        max_candles: int,
    ) -> bool:
        if not bool(self.settings.get("performance.market_fast_mtf_background_refresh", False)):
            return False
        now_perf = time.monotonic()
        with self._mtf_lock:
            cached = self._mtf_cache.get(key)
            if cached and (now_perf - float(cached[0])) <= cache_ttl and len(cached[1]) >= min_candles:
                return False
            if key in self._mtf_background_inflight:
                return False
            max_workers = max(1, int(self.settings.get("performance.mtf_background_max_workers", 1) or 1))
            if len(self._mtf_background_inflight) >= max_workers:
                return False
            self._mtf_background_inflight.add(key)

        def _worker() -> None:
            stage_started = time.perf_counter()
            result_status = "OK"
            normalized: List[Dict[str, Any]] = []
            try:
                candles = kite.historical_data(int(token), from_dt, to_dt, interval, False, False)
                normalized = self._normalize_mtf_candles(candles or [], max_candles)
                if len(normalized) < min_candles:
                    result_status = "INSUFFICIENT_ROWS"
            except Exception as exc:
                result_status = f"ERROR:{type(exc).__name__}"
            elapsed_ms = round((time.perf_counter() - stage_started) * 1000.0, 3)
            with self._mtf_lock:
                try:
                    if result_status == "OK" and len(normalized) >= min_candles:
                        self._mtf_cache[key] = (time.monotonic(), list(normalized))
                        self._mtf_failed_until.pop(key, None)
                    else:
                        self._mtf_failed_until[key] = time.monotonic() + failure_cooldown
                finally:
                    self._mtf_background_inflight.discard(key)
            self._mtf_progress_log(
                "MTF_BACKGROUND_REFRESH_COMPLETED" if result_status == "OK" and len(normalized) >= min_candles else "MTF_BACKGROUND_REFRESH_DEGRADED",
                instrument,
                tf,
                elapsed_ms=elapsed_ms,
                result_status=result_status,
                rows=len(normalized),
                cache_write=bool(result_status == "OK" and len(normalized) >= min_candles),
            )

        try:
            thread = threading.Thread(target=_worker, name=f"oe-mtf-bg-{instrument}-{tf}", daemon=True)
            thread.start()
            self._mtf_progress_log("MTF_BACKGROUND_REFRESH_QUEUED", instrument, tf, rows=0, interval=interval)
            return True
        except Exception as exc:
            with self._mtf_lock:
                self._mtf_background_inflight.discard(key)
            self._mtf_progress_log("MTF_BACKGROUND_REFRESH_QUEUE_FAILED", instrument, tf, rows=0, reason=repr(exc))
            return False

    def _mtf_progress_log(self, status: str, instrument: str, tf: str, **extra: Any) -> None:
        if not bool(self.settings.get("performance.console_stage_trace_enabled", True)):
            return
        payload = {
            "status": status,
            "symbol": instrument,
            "stage": "MTF_HISTORICAL_FETCH",
            "timeframe": tf,
            "timestamp": datetime.now().isoformat(),
        }
        payload.update(extra)
        try:
            print(json.dumps(payload, ensure_ascii=False), flush=True)
        except Exception:
            pass


    def _build_mtf_from_kite(self, kite: Any, index_quote: Dict[str, Any], instrument: str, deadline_context: Any | None = None) -> Dict[str, List[Dict[str, Any]]]:
        """Fetch bounded live-session historical candles for chart intelligence.

        v11_28_133 upgrade:
        - use real Kite candle cache with short TTL;
        - cooldown failed/time-out timeframe calls so a slow 1m endpoint is not
          retried every scan cycle;
        - keep degraded MTF context explicit instead of blocking the hot path.
        """
        token = index_quote.get("instrument_token")
        if not token or not hasattr(kite, "historical_data"):
            return {}
        from datetime import timedelta
        now = self._now_market_naive()
        lookback_days = int(self.settings.get("chart_intelligence.lookback_days", 3))
        from_dt = now - timedelta(days=lookback_days)
        market_fast = bool(self.settings.get("performance.market_fast_mode", True))
        configured_tfs = self.settings.get("chart_intelligence.timeframes", None)
        if market_fast:
            configured_tfs = self.settings.get("performance.market_fast_mtf_timeframes", configured_tfs or ["1m", "5m"])
        tf_values: List[str] = []
        candidates = configured_tfs or [self.settings.get("timeframes.base", "1m"), self.settings.get("timeframes.primary", "5m"), *self.settings.get("timeframes.confirmation", ["3m", "15m", "30m"])]
        for tf in candidates:
            tf_s = str(tf)
            if tf_s not in tf_values:
                tf_values.append(tf_s)
        max_tfs = int(self.settings.get("performance.market_fast_max_mtf_timeframes", 2 if market_fast else len(tf_values)) or len(tf_values))
        tf_values = tf_values[: max(1, max_tfs)]
        per_call_timeout = float(self.settings.get("performance.historical_data_timeout_seconds", 0.8 if market_fast else self.settings.get("broker.api_timeout_seconds", 2.0)) or 1.0)
        total_budget = float(self.settings.get("performance.historical_data_total_budget_seconds", 1.8 if market_fast else 5.0) or 2.0)
        cache_ttl = float(self.settings.get("performance.historical_data_cache_ttl_seconds", 75 if market_fast else 30) or 60)
        failure_cooldown = float(self.settings.get("performance.historical_data_failure_cooldown_seconds", 90 if market_fast else 20) or 60)
        min_remaining_ms = float(self.settings.get("performance.mtf_min_remaining_scan_budget_ms", 2200 if market_fast else 0) or 0)
        min_candles = int(self.settings.get("chart_intelligence.min_candles", 20) or 20)
        max_candles = int(self.settings.get("chart_intelligence.max_candles_per_tf", 160) or 160)
        total_started = time.perf_counter()
        now_perf = time.monotonic()
        out: Dict[str, List[Dict[str, Any]]] = {}
        degraded: List[Dict[str, Any]] = []
        self._last_mtf_degraded = []
        for tf in tf_values:
            key = self._mtf_cache_key(token, tf)
            if market_fast and str(tf).lower() in {"1m", "minute"} and bool(self.settings.get("performance.market_fast_skip_1m_historical_hot_path", False)):
                cached = self._mtf_cache.get(key)
                if cached and (now_perf - float(cached[0])) <= cache_ttl and len(cached[1]) >= min_candles:
                    out[tf] = list(cached[1])
                    self._mtf_progress_log("MTF_HISTORICAL_FETCH_CACHE_HIT", instrument, tf, rows=len(out[tf]), cache_age_ms=round((now_perf - cached[0]) * 1000.0, 3))
                else:
                    queued = self._submit_mtf_background_refresh(
                        kite=kite, token=token, from_dt=from_dt, to_dt=now, interval=self._kite_interval(tf),
                        instrument=instrument, tf=tf, key=key, cache_ttl=cache_ttl,
                        failure_cooldown=failure_cooldown, min_candles=min_candles, max_candles=max_candles,
                    )
                    reason = "MARKET_FAST_SKIP_1M_HOT_PATH_BACKGROUND_REFRESH_QUEUED" if queued else "MARKET_FAST_SKIP_1M_HOT_PATH"
                    degraded.append({"timeframe": tf, "reason": reason})
                    self._mtf_progress_log("MTF_HISTORICAL_FETCH_COOLDOWN_SKIP", instrument, tf, rows=0, fallback="BACKGROUND" if queued else "NONE", cooldown_remaining_ms=0.0, reason=reason)
                continue
            if market_fast and str(tf).lower() in {"5m", "5minute"} and bool(self.settings.get("performance.market_fast_skip_5m_historical_if_no_cache", False)):
                cached = self._mtf_cache.get(key)
                if cached and (now_perf - float(cached[0])) <= cache_ttl and len(cached[1]) >= min_candles:
                    out[tf] = list(cached[1])
                    self._mtf_progress_log("MTF_HISTORICAL_FETCH_CACHE_HIT", instrument, tf, rows=len(out[tf]), cache_age_ms=round((now_perf - cached[0]) * 1000.0, 3))
                else:
                    queued = self._submit_mtf_background_refresh(
                        kite=kite, token=token, from_dt=from_dt, to_dt=now, interval=self._kite_interval(tf),
                        instrument=instrument, tf=tf, key=key, cache_ttl=cache_ttl,
                        failure_cooldown=failure_cooldown, min_candles=min_candles, max_candles=max_candles,
                    )
                    reason = "MARKET_FAST_SKIP_5M_HOT_PATH_BACKGROUND_REFRESH_QUEUED" if queued else "MARKET_FAST_SKIP_5M_HOT_PATH_NO_CACHE"
                    degraded.append({"timeframe": tf, "reason": reason})
                    self._mtf_progress_log("MTF_HISTORICAL_FETCH_COOLDOWN_SKIP", instrument, tf, rows=0, fallback="BACKGROUND" if queued else "NONE", cooldown_remaining_ms=0.0, reason=reason)
                continue
            cached = self._mtf_cache.get(key)
            if cached and (now_perf - float(cached[0])) <= cache_ttl and len(cached[1]) >= min_candles:
                out[tf] = list(cached[1])
                self._mtf_progress_log("MTF_HISTORICAL_FETCH_CACHE_HIT", instrument, tf, rows=len(out[tf]), cache_age_ms=round((now_perf - cached[0]) * 1000.0, 3))
                continue

            cooldown_until = float(self._mtf_failed_until.get(key, 0.0) or 0.0)
            if cooldown_until > now_perf:
                if cached and len(cached[1]) >= min_candles:
                    out[tf] = list(cached[1])
                    self._mtf_progress_log("MTF_HISTORICAL_FETCH_COOLDOWN_SKIP", instrument, tf, rows=len(out[tf]), fallback="CACHE", cooldown_remaining_ms=round((cooldown_until - now_perf) * 1000.0, 3))
                else:
                    degraded.append({"timeframe": tf, "reason": "COOLDOWN_AFTER_PREVIOUS_FAILURE"})
                    self._mtf_progress_log("MTF_HISTORICAL_FETCH_COOLDOWN_SKIP", instrument, tf, rows=0, fallback="NONE", cooldown_remaining_ms=round((cooldown_until - now_perf) * 1000.0, 3))
                continue

            if time.perf_counter() - total_started > total_budget:
                degraded.append({"timeframe": tf, "reason": "MTF_TOTAL_BUDGET_EXCEEDED"})
                self._mtf_progress_log("SYMBOL_SCAN_STAGE_SKIPPED", instrument, tf, reason="MTF_TOTAL_BUDGET_EXCEEDED", elapsed_ms=round((time.perf_counter() - total_started) * 1000.0, 3))
                break

            remaining_ms = self._deadline_remaining_ms(deadline_context)
            required_ms = per_call_timeout * 1000.0 + min_remaining_ms
            if remaining_ms is not None and market_fast and remaining_ms < required_ms:
                degraded.append({"timeframe": tf, "reason": "SCAN_BUDGET_GUARD_SKIP", "remaining_ms": round(remaining_ms, 3), "required_ms": round(required_ms, 3)})
                self._mtf_progress_log(
                    "MTF_HISTORICAL_FETCH_COOLDOWN_SKIP",
                    instrument,
                    tf,
                    rows=0,
                    fallback="NONE",
                    cooldown_remaining_ms=0.0,
                    reason="SCAN_BUDGET_GUARD_SKIP",
                    remaining_ms=round(remaining_ms, 3),
                    required_ms=round(required_ms, 3),
                )
                break

            interval = self._kite_interval(tf)
            stage_started = time.perf_counter()
            self._mtf_progress_log("MTF_HISTORICAL_FETCH_CACHE_MISS", instrument, tf, cache_ttl_seconds=cache_ttl)
            self._mtf_progress_log("SYMBOL_SCAN_STAGE_STARTED", instrument, tf, timeout_budget_ms=round(per_call_timeout * 1000.0, 3))
            candles = []
            executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix=f"oe-mtf-{instrument}-{tf}")
            future = executor.submit(kite.historical_data, int(token), from_dt, now, interval, False, False)
            try:
                candles = future.result(timeout=per_call_timeout)
                result_status = "OK"
            except FutureTimeoutError:
                result_status = "TIMEOUT"
                candles = []
            except Exception as exc:
                result_status = f"ERROR:{type(exc).__name__}"
                candles = []
            finally:
                executor.shutdown(wait=False, cancel_futures=True)
            normalized = self._normalize_mtf_candles(candles, max_candles)
            elapsed_ms = round((time.perf_counter() - stage_started) * 1000.0, 3)
            if result_status == "OK" and len(normalized) >= min_candles:
                out[tf] = normalized
                with self._mtf_lock:
                    self._mtf_cache[key] = (time.monotonic(), list(normalized))
                    self._mtf_failed_until.pop(key, None)
                self._mtf_progress_log("MTF_HISTORICAL_FETCH_COMPLETED", instrument, tf, elapsed_ms=elapsed_ms, result_status="OK", rows=len(normalized))
            else:
                with self._mtf_lock:
                    self._mtf_failed_until[key] = time.monotonic() + failure_cooldown
                degraded.append({"timeframe": tf, "reason": result_status, "rows": len(normalized)})
                self._mtf_progress_log("MTF_HISTORICAL_FETCH_FAILED", instrument, tf, elapsed_ms=elapsed_ms, result_status=result_status, rows=len(normalized), cooldown_seconds=failure_cooldown)
                if cached and len(cached[1]) >= min_candles:
                    out[tf] = list(cached[1])
                    self._mtf_progress_log("MTF_HISTORICAL_FETCH_DEGRADED", instrument, tf, fallback="CACHE", rows=len(out[tf]), reason=result_status)
                else:
                    self._mtf_progress_log("MTF_HISTORICAL_FETCH_DEGRADED", instrument, tf, fallback="NONE", rows=0, reason=result_status)
        self._last_mtf_degraded = list(degraded)
        return out

    @staticmethod
    def _deadline_remaining_ms(deadline_context: Any | None) -> float | None:
        if deadline_context is None or not hasattr(deadline_context, "remaining_ms"):
            return None
        try:
            return float(deadline_context.remaining_ms())
        except Exception:
            return None


    def _kite_interval(self, tf: str) -> str:
        tf = str(tf).lower().strip()
        return {
            "1m": "minute", "minute": "minute", "3m": "3minute", "5m": "5minute",
            "10m": "10minute", "15m": "15minute", "30m": "30minute", "60m": "60minute",
            "1h": "60minute", "day": "day", "1d": "day",
        }.get(tf, tf)


    def _trading_date_key(self) -> str:
        try:
            return self._now_market_naive().date().isoformat()
        except Exception:
            return date.today().isoformat()

    def _instrument_master_version(self, instruments: List[Dict[str, Any]]) -> str:
        """Return a stable version for instrument static-template invalidation."""
        try:
            count = len(instruments or [])
            first_token = ""
            last_token = ""
            if count:
                first = instruments[0] or {}
                last = instruments[-1] or {}
                first_token = str(first.get("instrument_token") or first.get("tradingsymbol") or "")
                last_token = str(last.get("instrument_token") or last.get("tradingsymbol") or "")
            return f"records:{count}:first:{first_token}:last:{last_token}"
        except Exception:
            return f"source:{id(instruments)}"

    def _option_static_config_fingerprint(self) -> str:
        """Fingerprint only static-template-relevant config.

        Live quote freshness, risk, or strategy values are intentionally excluded
        because they must not invalidate immutable contract metadata.
        """
        keys = (
            "option_chain.strikes_around_atm",
            "option_chain.strike_window",
            "option_chain.max_strikes_around_atm",
            "option_chain.min_rows",
        )
        parts: List[str] = []
        for key in keys:
            try:
                parts.append(f"{key}={self.settings.get(key, '')}")
            except Exception:
                parts.append(f"{key}=")
        return "|".join(parts)

    def _static_template_key(
        self,
        instrument: str,
        expiry: str,
        instruments: List[Dict[str, Any]],
        window: int,
    ) -> OptionStaticTemplateKey:
        return OptionStaticTemplateKey(
            symbol=str(instrument).upper(),
            trading_date=self._trading_date_key(),
            expiry=str(expiry)[:10],
            strike_config=f"atm_window:{int(window)}",
            instrument_master_version=self._instrument_master_version(instruments),
            config_fingerprint=self._option_static_config_fingerprint(),
        )

    def _static_template_invalidation_reason(self, old_key: Any, new_key: OptionStaticTemplateKey) -> str:
        if old_key is None:
            return "COLD_START"
        try:
            if old_key.symbol != new_key.symbol:
                return "SYMBOL_CHANGED"
            if old_key.trading_date != new_key.trading_date:
                return "TRADING_DAY_CHANGED"
            if old_key.expiry != new_key.expiry:
                return "EXPIRY_CHANGED"
            if old_key.strike_config != new_key.strike_config:
                return "STRIKE_CONFIG_CHANGED"
            if old_key.instrument_master_version != new_key.instrument_master_version:
                return "INSTRUMENT_MASTER_CHANGED"
            if old_key.config_fingerprint != new_key.config_fingerprint:
                return "CONFIG_CHANGED"
        except Exception:
            return "KEY_COMPARISON_FAILED"
        return "CACHE_KEY_NOT_PRESENT"

    def _get_option_static_template(
        self,
        instruments: List[Dict[str, Any]],
        instrument: str,
        expiry: str,
        window: int,
    ) -> OptionStaticTemplateResult:
        key = self._static_template_key(instrument, expiry, instruments, window)
        cached = self._option_static_template_cache.get(key)
        if cached is not None:
            self._option_static_template_cache_meta["last_key"] = key
            self._option_static_template_cache_meta["last_invalidation_reason"] = "NONE"
            return OptionStaticTemplateResult(key, cached, True, "", "NONE")

        last_key = self._option_static_template_cache_meta.get("last_key")
        invalidation_reason = self._static_template_invalidation_reason(last_key, key)
        contracts: List[OptionStaticContract] = []
        for r in instruments or []:
            try:
                if not self._matches_underlying(r, instrument):
                    continue
                if str(r.get("expiry", ""))[:10] != str(expiry)[:10]:
                    continue
                if str(r.get("exchange", "")).upper() != "NFO":
                    continue
                side = str(r.get("instrument_type", "")).upper()
                if side not in {"CE", "PE"}:
                    continue
                strike = float(r.get("strike") or 0)
                tradingsymbol = str(r.get("tradingsymbol") or "")
                if strike <= 0 or not tradingsymbol:
                    continue
                contracts.append(
                    OptionStaticContract(
                        strike=strike,
                        side=side,
                        tradingsymbol=tradingsymbol,
                        instrument_token=r.get("instrument_token"),
                        lot_size=r.get("lot_size"),
                        exchange=str(r.get("exchange") or "NFO"),
                        expiry=str(r.get("expiry") or expiry)[:10],
                    )
                )
            except Exception:
                continue
        contracts_tuple = tuple(sorted(contracts, key=lambda c: (c.strike, c.side, c.tradingsymbol)))
        self._option_static_template_cache[key] = contracts_tuple
        self._option_static_template_cache_meta["last_key"] = key
        self._option_static_template_cache_meta["last_invalidation_reason"] = invalidation_reason
        return OptionStaticTemplateResult(key, contracts_tuple, False, "CACHE_EMPTY", invalidation_reason)

    def _build_live_quote_overlay(
        self,
        static_contract: OptionStaticContract,
        quote: Dict[str, Any],
        quote_received_at: datetime | None,
        quote_missing: bool,
    ) -> LiveQuoteOverlay:
        """Convert one Kite quote response into live fields without caching it."""
        sym = f"NFO:{static_contract.tradingsymbol}"
        depth = QuoteDepthParser.parse(quote)
        ltp = float(quote.get("last_price") or 0.0) if isinstance(quote, dict) else 0.0
        quote_dt, quote_ts_source = self._trusted_quote_timestamp(quote, quote_received_at)
        return LiveQuoteOverlay(
            ltp=ltp,
            bid=depth.best_bid,
            ask=depth.best_ask,
            bid_qty=depth.bid_qty,
            ask_qty=depth.ask_qty,
            volume=float(quote.get("volume") or 0.0) if isinstance(quote, dict) else 0.0,
            oi=float(quote.get("oi") or 0.0) if isinstance(quote, dict) else 0.0,
            depth_status=depth.status,
            missing_depth_reason=depth.missing_reason or "",
            depth_buy_present=depth.raw_depth_buy_present,
            depth_sell_present=depth.raw_depth_sell_present,
            executable_spread=depth.executable_spread,
            spread_pct=depth.spread_pct,
            quote_missing=quote_missing,
            quote_missing_reason="KITE_QUOTE_RESPONSE_MISSING_FOR_SYMBOL" if quote_missing else "",
            quote_timestamp=self._quote_time_string(quote_dt),
            quote_timestamp_source=quote_ts_source,
            quote_received_at=self._quote_time_string(quote_received_at),
            exchange_timestamp=self._quote_time_string(quote.get("exchange_timestamp")),
            last_trade_time=self._quote_time_string(quote.get("last_trade_time")),
            last_trade_age_seconds=self._quote_age_seconds(quote.get("last_trade_time")),
            quote_age_seconds=self._quote_age_seconds(quote, received_at=quote_received_at),
            broker_quote_key=sym,
        )

    def _build_rows_from_master_and_quote(
        self,
        kite: Any,
        instruments: List[Dict[str, Any]],
        instrument: str,
        expiry: str,
        spot: float,
        timings: Dict[str, float] | None = None,
    ) -> List[Dict[str, Any]]:
        """Build live option rows from cached static contracts + fresh quote overlay.

        Phase 1 root fix:
        - static option contract metadata is cached by symbol/date/expiry/config/instrument version;
        - live quote truth is fetched fresh for the selected ATM window every scan;
        - the old spot-sensitive 3-second full-row cache is intentionally bypassed;
        - telemetry splits static template cache, quote fetch/parse, and live overlay timings.
        """
        timings = timings if timings is not None else {}
        window = int(self.settings.get("option_chain.strikes_around_atm", self.settings.get("option_chain.strike_window", 4)) or 4)
        window = max(1, min(window, int(self.settings.get("option_chain.max_strikes_around_atm", 8) or 8)))

        t_static = time.perf_counter()
        template = self._get_option_static_template(instruments, instrument, expiry, window)
        self._time_block(timings, "snapshot_provider.static_template_cache_ms", t_static)
        # Phase 1 verification aliases: expose the static-template build/lookup
        # cost under the exact remediation-metric names expected by the
        # completion checklist.  The value is the cache lookup/build duration;
        # live quote truth is timed separately as live_overlay_ms.
        timings["snapshot_provider.raw_option_rows_template_build_ms"] = timings.get("snapshot_provider.static_template_cache_ms", 0.0)
        timings["snapshot_provider.static_template_build_ms"] = timings.get("snapshot_provider.static_template_cache_ms", 0.0)
        timings["snapshot_provider.raw_option_rows_template_cache_hit"] = 1.0 if template.cache_hit else 0.0
        timings["snapshot_provider.raw_option_rows_cache_hit"] = 1.0 if template.cache_hit else 0.0
        timings["snapshot_provider.raw_option_rows_cache_miss_reason"] = template.miss_reason or ""
        timings["snapshot_provider.raw_option_rows_cache_invalidation_reason"] = template.invalidation_reason or "NONE"
        timings["snapshot_provider.raw_option_rows_template_count"] = float(len(template.contracts))
        timings["snapshot_provider.option_static_template_cache_size"] = float(len(self._option_static_template_cache))
        # Compatibility aliases expected by the remediation blueprint.
        timings["snapshot_provider.option_instrument_index_ms"] = timings.get("snapshot_provider.static_template_cache_ms", 0.0)
        if not template.contracts:
            timings["snapshot_provider.raw_option_rows_count"] = 0.0
            return []

        strikes = sorted({float(c.strike) for c in template.contracts if float(c.strike) > 0})
        step = self._infer_step(strikes)
        atm = min(strikes, key=lambda x: abs(x - spot)) if strikes else round(spot / 100) * 100
        selected_strikes = {s for s in strikes if abs(s - atm) <= step * window}
        selected_contracts = [c for c in template.contracts if c.strike in selected_strikes]
        by_key: Dict[Tuple[float, str], OptionStaticContract] = {(c.strike, c.side): c for c in selected_contracts}
        symbols = [f"NFO:{c.tradingsymbol}" for c in selected_contracts if c.tradingsymbol]
        if not symbols:
            timings["snapshot_provider.raw_option_rows_count"] = 0.0
            return []

        quotes: Dict[str, Dict[str, Any]] = {}
        quote_received_at_by_symbol: Dict[str, datetime] = {}
        total_quote_started = time.perf_counter()
        quote_batch_count = 0
        quote_missing_count = 0
        quote_error_statuses: List[str] = []
        for i in range(0, len(symbols), 200):
            batch_symbols = symbols[i : i + 200]
            batch_quotes, batch_received_at, batch_status = self._kite_quote_with_timing(kite, batch_symbols, timings, f"option_quote_batch_{quote_batch_count}_ms")
            quote_batch_count += 1
            if batch_status != "OK":
                quote_error_statuses.append(batch_status)
            quotes.update(batch_quotes)
            for sym in batch_symbols:
                if sym in batch_quotes:
                    quote_received_at_by_symbol[sym] = batch_received_at
                else:
                    quote_missing_count += 1
        timings["snapshot_provider.option_quote_fetch_ms"] = round((time.perf_counter() - total_quote_started) * 1000.0, 3)
        timings["snapshot_provider.option_quote_batch_ms"] = timings["snapshot_provider.option_quote_fetch_ms"]
        timings["option_quote_symbols"] = float(len(symbols))
        timings["option_quote_returned"] = float(len(quotes))
        timings["option_quote_missing"] = float(quote_missing_count)
        timings["option_quote_batches"] = float(quote_batch_count)
        if quote_error_statuses:
            timings["option_quote_error_count"] = float(len(quote_error_statuses))

        t_parse = time.perf_counter()
        live_overlay_by_symbol: Dict[str, LiveQuoteOverlay] = {}
        for contract in selected_contracts:
            sym = f"NFO:{contract.tradingsymbol}"
            qt = quotes.get(sym, {})
            live_overlay_by_symbol[sym] = self._build_live_quote_overlay(
                static_contract=contract,
                quote=qt,
                quote_received_at=quote_received_at_by_symbol.get(sym),
                quote_missing=sym not in quotes,
            )
        self._time_block(timings, "snapshot_provider.quote_parse_ms", t_parse)

        t_overlay = time.perf_counter()
        rows: List[Dict[str, Any]] = []
        for strike in sorted(selected_strikes):
            row: Dict[str, Any] = {"strike": strike}
            for opt, side in (("CE", "ce"), ("PE", "pe")):
                contract = by_key.get((strike, opt))
                if not contract:
                    continue
                sym = f"NFO:{contract.tradingsymbol}"
                live = live_overlay_by_symbol.get(sym)
                if live is None:
                    continue
                row[f"{side}_ltp"] = live.ltp
                row[f"{side}_bid"] = live.bid if live.bid is not None else 0.0
                row[f"{side}_ask"] = live.ask if live.ask is not None else 0.0
                row[f"{side}_mid"] = ((live.bid + live.ask) / 2) if (live.bid is not None and live.ask is not None and live.bid > 0 and live.ask > 0) else ""
                row[f"{side}_depth_status"] = live.depth_status
                row[f"{side}_missing_depth_reason"] = live.missing_depth_reason
                row[f"{side}_depth_buy_present"] = live.depth_buy_present
                row[f"{side}_depth_sell_present"] = live.depth_sell_present
                row[f"{side}_executable_spread"] = live.executable_spread if live.executable_spread is not None else ""
                row[f"{side}_spread_pct"] = live.spread_pct if live.spread_pct is not None else ""
                row[f"{side}_volume"] = live.volume
                row[f"{side}_oi"] = live.oi
                row[f"{side}_tradingsymbol"] = contract.tradingsymbol
                row[f"{side}_instrument_token"] = contract.instrument_token
                row[f"{side}_lot_size"] = contract.lot_size
                row[f"{side}_bid_qty"] = live.bid_qty if live.bid_qty is not None else 0
                row[f"{side}_ask_qty"] = live.ask_qty if live.ask_qty is not None else 0
                row[f"{side}_quote_missing"] = live.quote_missing
                row[f"{side}_quote_missing_reason"] = live.quote_missing_reason
                row[f"{side}_quote_timestamp"] = live.quote_timestamp
                row[f"{side}_quote_timestamp_source"] = live.quote_timestamp_source
                row[f"{side}_quote_received_at"] = live.quote_received_at
                row[f"{side}_exchange_timestamp"] = live.exchange_timestamp
                row[f"{side}_last_trade_time"] = live.last_trade_time
                row[f"{side}_last_trade_age_seconds"] = live.last_trade_age_seconds
                row[f"{side}_quote_age_seconds"] = live.quote_age_seconds
                row[f"{side}_quote_freshness"] = live.quote_age_seconds
                row[f"{side}_broker_ltp"] = live.ltp
                row[f"{side}_kite_ltp"] = live.ltp
                row[f"{side}_broker_quote_key"] = live.broker_quote_key
            rows.append(row)
        self._time_block(timings, "snapshot_provider.live_overlay_ms", t_overlay)
        self._retry_stale_required_quotes_once(kite, rows, atm, step, timings)
        timings["snapshot_provider.raw_option_rows_count"] = float(len(rows))
        timings["snapshot_provider.selected_static_contract_count"] = float(len(selected_contracts))
        timings["snapshot_provider.selected_strike_count"] = float(len(selected_strikes))
        return rows

    def _retry_stale_required_quotes_once(self, kite: Any, rows: List[Dict[str, Any]], atm: float, step: float, timings: Dict[str, float]) -> None:
        """Retry required ATM-band stale/missing quotes exactly once.

        Phase 2 keeps the retry in the live snapshot provider where Kite access
        already exists.  The quote truth classifier remains pure/import-safe.
        Non-selected rows are intentionally not retried on the hot path; they can
        be excluded/degraded by the truth layer without blocking the symbol.
        """
        if not bool(self.settings.get("quote_truth.retry_selected_stale_quotes", False)):
            return
        max_age = float(self.settings.get("quote_truth.selected_leg_max_age_seconds", self.settings.get("risk.stale_feed_seconds", 5)) or 5)
        band_count = int(self.settings.get("option_chain.atm_band_strikes_per_side", min(2, int(self.settings.get("option_chain.required_depth_each_side", 2) or 2))) or 1)
        band_width = float(step or 50.0) * max(0, band_count)
        retry_symbols: List[str] = []
        retry_map: Dict[str, tuple[Dict[str, Any], str]] = {}
        for row in rows or []:
            try:
                required = abs(float(row.get("strike") or 0.0) - float(atm or 0.0)) <= band_width
            except Exception:
                required = False
            if not required:
                continue
            for side in ("ce", "pe"):
                try:
                    raw_age = row.get(f"{side}_quote_age_seconds")
                    if raw_age in (None, ""):
                        raw_age = row.get(f"{side}_quote_freshness")
                    age = float(raw_age if raw_age not in (None, "") else 999999.0)
                except Exception:
                    age = 999999.0
                missing = bool(row.get(f"{side}_quote_missing"))
                if not missing and age <= max_age:
                    continue
                key = str(row.get(f"{side}_broker_quote_key") or "")
                if not key and row.get(f"{side}_tradingsymbol"):
                    key = f"NFO:{row.get(f'{side}_tradingsymbol')}"
                if key and key not in retry_map:
                    retry_symbols.append(key)
                    retry_map[key] = (row, side)
        if not retry_symbols:
            timings["snapshot_provider.selected_stale_quote_retry_count"] = 0.0
            return
        retry_limit = max(1, int(self.settings.get("quote_truth.stale_quote_retry_count", 1) or 1))
        retry_symbols = retry_symbols[:200]
        refreshed_total = 0
        started = time.perf_counter()
        retry_timeout = float(self.settings.get("quote_truth.stale_quote_retry_timeout_ms", 700) or 700) / 1000.0
        for attempt in range(retry_limit):
            quotes, received_at, status = self._kite_quote_with_timing(kite, retry_symbols, timings, f"selected_stale_quote_retry_{attempt}_ms", timeout_seconds=retry_timeout)
            if status != "OK" or not quotes:
                continue
            for key, quote in quotes.items():
                target = retry_map.get(key)
                if not target:
                    continue
                row, side = target
                # Re-parse real Kite response; no synthetic LTP-to-bid/ask fallback.
                depth = QuoteDepthParser.parse(quote)
                row[f"{side}_ltp"] = float(quote.get("last_price") or 0.0) if isinstance(quote, dict) else 0.0
                row[f"{side}_bid"] = depth.best_bid if depth.best_bid is not None else 0.0
                row[f"{side}_ask"] = depth.best_ask if depth.best_ask is not None else 0.0
                row[f"{side}_mid"] = ((depth.best_bid + depth.best_ask) / 2) if (depth.best_bid is not None and depth.best_ask is not None and depth.best_bid > 0 and depth.best_ask > 0) else ""
                row[f"{side}_depth_status"] = depth.status
                row[f"{side}_missing_depth_reason"] = depth.missing_reason or ""
                row[f"{side}_depth_buy_present"] = depth.raw_depth_buy_present
                row[f"{side}_depth_sell_present"] = depth.raw_depth_sell_present
                row[f"{side}_executable_spread"] = depth.executable_spread if depth.executable_spread is not None else ""
                row[f"{side}_spread_pct"] = depth.spread_pct if depth.spread_pct is not None else ""
                row[f"{side}_volume"] = float(quote.get("volume") or 0.0) if isinstance(quote, dict) else 0.0
                row[f"{side}_oi"] = float(quote.get("oi") or 0.0) if isinstance(quote, dict) else 0.0
                row[f"{side}_bid_qty"] = depth.bid_qty if depth.bid_qty is not None else 0
                row[f"{side}_ask_qty"] = depth.ask_qty if depth.ask_qty is not None else 0
                quote_dt, quote_source = self._trusted_quote_timestamp(quote, received_at)
                row[f"{side}_quote_missing"] = False
                row[f"{side}_quote_missing_reason"] = ""
                row[f"{side}_quote_timestamp"] = self._quote_time_string(quote_dt)
                row[f"{side}_quote_timestamp_source"] = quote_source
                row[f"{side}_quote_received_at"] = self._quote_time_string(received_at)
                row[f"{side}_exchange_timestamp"] = self._quote_time_string(quote.get("exchange_timestamp"))
                row[f"{side}_last_trade_time"] = self._quote_time_string(quote.get("last_trade_time"))
                row[f"{side}_last_trade_age_seconds"] = self._quote_age_seconds(quote.get("last_trade_time"))
                refreshed_age = self._quote_age_seconds(quote, received_at=received_at)
                row[f"{side}_quote_age_seconds"] = refreshed_age
                row[f"{side}_quote_freshness"] = refreshed_age
                refreshed_total += 1
        timings["snapshot_provider.selected_stale_quote_retry_count"] = float(len(retry_symbols))
        timings["snapshot_provider.selected_stale_quote_retry_success_count"] = float(refreshed_total)
        timings["snapshot_provider.selected_stale_quote_retry_total_ms"] = round((time.perf_counter() - started) * 1000.0, 3)

    def _quality(
        self,
        source: str,
        market: MarketSnapshot,
        rows: List[Dict[str, Any]],
        stale_seconds: float,
        gate: Any | None = None,
        stage_timings_ms: Dict[str, float] | None = None,
        diagnostics: Dict[str, Any] | None = None,
    ) -> DataQualityReport:
        missing: List[str] = []
        fatal: List[str] = []
        warnings: List[str] = []
        if market.spot_price <= 0:
            fatal.append("Invalid live spot/index price from Kite")
        if gate is not None:
            fatal.extend(list(getattr(gate, "fatal", []) or []))
            warnings.extend(list(getattr(gate, "warnings", []) or []))
            if not getattr(gate, "has_oi", False):
                missing.append("oi")
            if not getattr(gate, "has_bid_ask", False):
                missing.append("bid_ask")
            if not getattr(gate, "has_greeks", False):
                missing.append("iv_greeks")
        else:
            if not rows:
                fatal.append("No live option chain rows from Kite")
            min_rows = int(self.settings.get("option_chain.min_rows", 8))
            if len(rows) < min_rows:
                fatal.append(f"Insufficient live option-chain rows: {len(rows)} < {min_rows}")
            required_fields = ("strike", "ce_ltp", "pe_ltp", "ce_bid", "ce_ask", "pe_bid", "pe_ask")
            for field in required_fields:
                if rows and any(field not in r for r in rows):
                    missing.append(field)
            if missing:
                fatal.append("Missing required live option-chain fields: " + ", ".join(sorted(set(missing))))
        max_age = float(self.settings.get("risk.stale_feed_seconds", 5))
        if stale_seconds > max_age:
            fatal.append(f"Feed stale: {stale_seconds:.1f}s > {max_age:.1f}s")
        # de-duplicate while preserving order
        fatal = list(dict.fromkeys([f for f in fatal if f]))
        missing = list(dict.fromkeys([m for m in missing if m]))
        warnings = list(dict.fromkeys([w for w in warnings if w]))
        return DataQualityReport(not fatal, source, stale_seconds, missing, [], warnings, fatal, dict(stage_timings_ms or {}), dict(diagnostics or {}))

    def _blocked(self, instrument: str, source: str, fatal: List[str]) -> LiveSnapshotBundle:
        now = datetime.now()
        market = MarketSnapshot(now, instrument, 0.0, metadata={"source": source, "fatal": fatal})
        return LiveSnapshotBundle(
            market,
            [],
            "",
            source,
            DataQualityReport(False, source, 999.0, fatal=fatal, diagnostics={"blocked_source": source}),
        )

    def _expiry_universe(self, records: List[Dict[str, Any]], instrument: str) -> List[str]:
        """Return the real broker/instrument-master expiry universe for a symbol.

        This never fabricates monthly/weekly expiries.  It is used for reporting
        and strategy limitation truth so dashboard/report output can distinguish
        a genuine single-expiry source from a complete term-structure universe.
        """
        expiries: List[date] = []
        for r in records:
            if not self._matches_underlying(r, instrument):
                continue
            exp = r.get("expiry")
            if not exp:
                continue
            if isinstance(exp, date):
                d = exp
            else:
                try:
                    d = datetime.fromisoformat(str(exp)[:10]).date()
                except Exception:
                    continue
            if d not in expiries:
                expiries.append(d)
        return [d.isoformat() for d in sorted(expiries)]

    def _nearest_expiry(self, records: List[Dict[str, Any]], instrument: str) -> str:
        expiries = self._expiry_universe(records, instrument)
        if not expiries:
            raise RuntimeError(f"No option expiry found for {instrument} in Kite instrument master")
        today = date.today()
        future_or_current = [exp for exp in expiries if datetime.fromisoformat(str(exp)[:10]).date() >= today]
        return future_or_current[0] if future_or_current else expiries[-1]

    def _matches_underlying(self, row: Dict[str, Any], instrument: str) -> bool:
        inst = instrument.upper().replace(" ", "")
        ts = str(row.get("tradingsymbol", "")).upper()
        name = str(row.get("name", "")).upper().replace(" ", "")
        if inst == "NIFTY":
            return ts.startswith("NIFTY") and not ts.startswith("BANKNIFTY") and name in {"NIFTY", "NIFTY50", ""}
        if inst in {"BANKNIFTY", "NIFTYBANK"}:
            return ts.startswith("BANKNIFTY") or name in {"BANKNIFTY", "NIFTYBANK"}
        return ts.startswith(inst) or name == inst

    def _index_symbol(self, instrument: str) -> str:
        return {"NIFTY": "NIFTY 50", "BANKNIFTY": "NIFTY BANK"}.get(instrument.upper(), instrument)

    def _infer_step(self, strikes: List[float]) -> int:
        diffs = sorted({int(abs(strikes[i] - strikes[i - 1])) for i in range(1, len(strikes)) if strikes[i] != strikes[i - 1]})
        return diffs[0] if diffs else 100
