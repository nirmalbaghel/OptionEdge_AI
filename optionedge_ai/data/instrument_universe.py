from __future__ import annotations

import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from enum import Enum
from typing import Any, Iterable, Mapping

from optionedge_ai.broker.instrument_master import InstrumentRecord, KiteInstrumentMaster
from optionedge_ai.data.subscription_planner import SubscriptionCandidate


SUPPORTED_UNIVERSE_SYMBOLS = {"NIFTY", "BANKNIFTY"}


class UniverseReadinessState(str, Enum):
    PRESTART = "PRESTART"
    WARMING = "WARMING"
    UNIVERSE_READY = "UNIVERSE_READY"
    DATA_READY = "DATA_READY"
    TRADE_READY = "TRADE_READY"
    DEGRADED = "DEGRADED"
    HALTED = "HALTED"


@dataclass(frozen=True)
class InstrumentContract:
    instrument_token: int
    exchange: str
    tradingsymbol: str
    underlying: str
    expiry: str
    strike: float
    option_type: str
    lot_size: int
    tick_size: float
    atm_distance: int
    selected_leg: bool = False
    required: bool = False

    def to_subscription_candidate(self) -> SubscriptionCandidate:
        return SubscriptionCandidate(
            instrument_token=int(self.instrument_token),
            tradingsymbol=self.tradingsymbol,
            underlying=self.underlying,
            expiry=self.expiry,
            strike=float(self.strike),
            atm_distance=int(self.atm_distance),
            selected_leg=bool(self.selected_leg),
            required=bool(self.required),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class InstrumentUniverseSnapshot:
    symbol: str
    readiness_state: str
    reason_codes: tuple[str, ...]
    snapshot_version: str
    created_at: str
    nearest_expiry: str = ""
    next_expiry: str = ""
    selected_expiry: str = ""
    selected_atm: float | None = None
    strike_range: tuple[float, ...] = field(default_factory=tuple)
    strike_spacing: float | None = None
    lot_size: int | None = None
    tick_size: float | None = None
    contracts: tuple[InstrumentContract, ...] = field(default_factory=tuple)
    missing_instrument_diagnostics: tuple[str, ...] = field(default_factory=tuple)
    stale_or_reused_token_warnings: tuple[str, ...] = field(default_factory=tuple)
    scan_time_instrument_resolve_calls: int = 0
    universe_build_ms: float = 0.0
    atm_rotation_ms: float = 0.0
    subscription_health_status: str = "NOT_PLANNED"
    schema_version: str = "instrument_universe_snapshot.v1"

    @property
    def subscription_plan_version(self) -> str:
        return f"{self.snapshot_version}:contracts={len(self.contracts)}"

    def subscription_candidates(self, selected_tradingsymbols: Iterable[str] = ()) -> tuple[SubscriptionCandidate, ...]:
        selected = {str(s or "").upper() for s in selected_tradingsymbols if str(s or "").strip()}
        out: list[SubscriptionCandidate] = []
        for contract in self.contracts:
            selected_leg = contract.selected_leg or contract.tradingsymbol.upper() in selected
            out.append(
                SubscriptionCandidate(
                    instrument_token=contract.instrument_token,
                    tradingsymbol=contract.tradingsymbol,
                    underlying=contract.underlying,
                    expiry=contract.expiry,
                    strike=contract.strike,
                    atm_distance=contract.atm_distance,
                    selected_leg=selected_leg,
                    required=contract.required,
                )
            )
        return tuple(out)

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "readiness_state": self.readiness_state,
            "reason_codes": list(self.reason_codes),
            "snapshot_version": self.snapshot_version,
            "created_at": self.created_at,
            "nearest_expiry": self.nearest_expiry,
            "next_expiry": self.next_expiry,
            "selected_expiry": self.selected_expiry,
            "selected_atm": self.selected_atm,
            "strike_range": list(self.strike_range),
            "strike_spacing": self.strike_spacing,
            "lot_size": self.lot_size,
            "tick_size": self.tick_size,
            "contracts": [c.to_dict() for c in self.contracts],
            "missing_instrument_diagnostics": list(self.missing_instrument_diagnostics),
            "stale_or_reused_token_warnings": list(self.stale_or_reused_token_warnings),
            "scan_time_instrument_resolve_calls": self.scan_time_instrument_resolve_calls,
            "universe_snapshot_version": self.snapshot_version,
            "subscription_plan_version": self.subscription_plan_version,
            "universe_build_ms": self.universe_build_ms,
            "atm_rotation_ms": self.atm_rotation_ms,
            "subscription_health_status": self.subscription_health_status,
            "schema_version": self.schema_version,
        }


class InstrumentUniverseStore:
    """Thread-safe immutable universe snapshot store for supported index options."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._snapshots: dict[str, InstrumentUniverseSnapshot] = {}

    def publish(self, snapshot: InstrumentUniverseSnapshot) -> InstrumentUniverseSnapshot:
        with self._lock:
            self._snapshots[_normalize_symbol(snapshot.symbol)] = snapshot
        return snapshot

    def read(self, symbol: str) -> InstrumentUniverseSnapshot | None:
        with self._lock:
            return self._snapshots.get(_normalize_symbol(symbol))

    def mark(self, symbol: str, state: UniverseReadinessState | str, reason: str) -> InstrumentUniverseSnapshot:
        normalized = _normalize_symbol(symbol)
        snapshot = InstrumentUniverseSnapshot(
            symbol=normalized,
            readiness_state=str(state.value if isinstance(state, UniverseReadinessState) else state),
            reason_codes=(str(reason),),
            snapshot_version=f"{normalized}:UNIVERSE:{int(time.time() * 1000)}",
            created_at=datetime.now().isoformat(timespec="milliseconds"),
            subscription_health_status="NOT_READY",
        )
        return self.publish(snapshot)

    def metrics(self, symbol: str | None = None) -> dict[str, Any]:
        with self._lock:
            snapshots = {k: v.to_dict() for k, v in self._snapshots.items()}
        if symbol:
            snap = snapshots.get(_normalize_symbol(symbol))
            return snap or {"symbol": _normalize_symbol(symbol), "readiness_state": UniverseReadinessState.PRESTART.value}
        return {
            "schema_version": "instrument_universe_store_metrics.v1",
            "symbols": sorted(snapshots),
            "snapshots": snapshots,
            "scan_time_instrument_resolve_calls": 0,
        }


class InstrumentUniverseBuilder:
    """Build pre-scan option-universe snapshots from the cached broker instrument master."""

    def __init__(
        self,
        master: KiteInstrumentMaster,
        *,
        exchange: str = "NFO",
        default_strike_window: int = 8,
    ) -> None:
        self.master = master
        self.exchange = exchange
        self.default_strike_window = max(0, int(default_strike_window or 0))
        self._last_atm: dict[str, float] = {}

    def build(
        self,
        symbol: str,
        *,
        spot_price: float | None,
        expiry: str | None = None,
        strike_window: int | None = None,
        selected_tradingsymbols: Iterable[str] = (),
    ) -> InstrumentUniverseSnapshot:
        started = time.perf_counter()
        normalized = _normalize_symbol(symbol)
        if normalized not in SUPPORTED_UNIVERSE_SYMBOLS:
            return self._blocked(normalized, UniverseReadinessState.HALTED, ("UNSUPPORTED_UNIVERSE_SYMBOL",), started)
        if not getattr(self.master, "records", None):
            self.master.load_from_cache()
        records = self._records_for_symbol(normalized)
        if not records:
            return self._blocked(normalized, UniverseReadinessState.HALTED, ("NO_PREBUILT_INSTRUMENT_UNIVERSE",), started)
        expiries = sorted({r.expiry for r in records if r.expiry is not None})
        if not expiries:
            return self._blocked(normalized, UniverseReadinessState.HALTED, ("NO_VALID_EXPIRIES_IN_UNIVERSE",), started)
        selected_expiry = KiteInstrumentMaster._parse_expiry(expiry) if expiry else expiries[0]
        if selected_expiry not in expiries:
            return self._blocked(normalized, UniverseReadinessState.HALTED, (f"EXPIRY_NOT_FOUND:{expiry or 'AUTO'}",), started)
        expiry_records = [r for r in records if r.expiry == selected_expiry and r.instrument_type in {"CE", "PE"}]
        strikes = sorted({float(r.strike) for r in expiry_records if float(r.strike or 0) > 0})
        if not strikes:
            return self._blocked(normalized, UniverseReadinessState.HALTED, ("NO_STRIKES_FOR_SELECTED_EXPIRY",), started)
        atm = self._selected_atm(strikes, spot_price)
        if atm is None:
            return self._blocked(
                normalized,
                UniverseReadinessState.WARMING,
                ("ATM_NOT_AVAILABLE_WITHOUT_SPOT_PRICE",),
                started,
                nearest_expiry=expiries[0],
                selected_expiry=selected_expiry,
                strikes=strikes,
            )
        window = self.default_strike_window if strike_window is None else max(0, int(strike_window or 0))
        strike_range = self._range_around_atm(strikes, atm, window)
        if not strike_range:
            return self._blocked(normalized, UniverseReadinessState.WARMING, ("ATM_STRIKE_RANGE_NOT_AVAILABLE",), started)
        spacing = self._strike_spacing(strikes)
        by_key = {(float(r.strike), r.instrument_type): r for r in expiry_records}
        selected = {str(s or "").upper() for s in selected_tradingsymbols if str(s or "").strip()}
        contracts: list[InstrumentContract] = []
        diagnostics: list[str] = []
        for strike in strike_range:
            distance = int(abs(strikes.index(float(strike)) - strikes.index(float(atm))))
            for option_type in ("CE", "PE"):
                rec = by_key.get((float(strike), option_type))
                if rec is None:
                    diagnostics.append(f"MISSING_{option_type}:{_format_strike(strike)}")
                    continue
                contracts.append(self._contract(rec, normalized, atm_distance=distance, selected=rec.tradingsymbol.upper() in selected))
        warnings = self._token_warnings(expiry_records)
        first = contracts[0] if contracts else None
        readiness = UniverseReadinessState.UNIVERSE_READY.value
        if diagnostics:
            readiness = UniverseReadinessState.DEGRADED.value if contracts else UniverseReadinessState.HALTED.value
        if warnings and readiness == UniverseReadinessState.UNIVERSE_READY.value:
            readiness = UniverseReadinessState.DEGRADED.value
        previous_atm = self._last_atm.get(normalized)
        atm_rotation_ms = 0.0 if previous_atm in (None, atm) else round((time.perf_counter() - started) * 1000.0, 3)
        self._last_atm[normalized] = float(atm)
        return InstrumentUniverseSnapshot(
            symbol=normalized,
            readiness_state=readiness,
            reason_codes=tuple(dict.fromkeys(diagnostics or warnings or ["UNIVERSE_READY"])),
            snapshot_version=self._snapshot_version(normalized, selected_expiry, len(contracts)),
            created_at=datetime.now().isoformat(timespec="milliseconds"),
            nearest_expiry=expiries[0].isoformat(),
            next_expiry=self._next_expiry(expiries, selected_expiry),
            selected_expiry=selected_expiry.isoformat(),
            selected_atm=atm,
            strike_range=tuple(float(x) for x in strike_range),
            strike_spacing=spacing,
            lot_size=first.lot_size if first else None,
            tick_size=first.tick_size if first else None,
            contracts=tuple(contracts),
            missing_instrument_diagnostics=tuple(dict.fromkeys(diagnostics)),
            stale_or_reused_token_warnings=tuple(warnings),
            scan_time_instrument_resolve_calls=0,
            universe_build_ms=round((time.perf_counter() - started) * 1000.0, 3),
            atm_rotation_ms=atm_rotation_ms,
            subscription_health_status="READY" if contracts else "NOT_READY",
        )

    def build_and_publish(self, store: InstrumentUniverseStore, symbol: str, **kwargs: Any) -> InstrumentUniverseSnapshot:
        return store.publish(self.build(symbol, **kwargs))

    def _records_for_symbol(self, symbol: str) -> list[InstrumentRecord]:
        today = date.today()
        aliases = set(KiteInstrumentMaster._underlying_aliases(symbol))
        return [
            r
            for r in self.master.records
            if r.exchange == self.exchange
            and r.expiry is not None
            and r.expiry >= today
            and r.instrument_type in {"CE", "PE"}
            and (r.name.upper() in aliases or any(r.tradingsymbol.upper().startswith(a) for a in aliases))
        ]

    def _contract(self, rec: InstrumentRecord, underlying: str, *, atm_distance: int, selected: bool) -> InstrumentContract:
        return InstrumentContract(
            instrument_token=int(rec.instrument_token),
            exchange=rec.exchange,
            tradingsymbol=rec.tradingsymbol,
            underlying=underlying,
            expiry=rec.expiry.isoformat() if rec.expiry else "",
            strike=float(rec.strike),
            option_type=rec.instrument_type,
            lot_size=int(rec.lot_size),
            tick_size=float(rec.tick_size),
            atm_distance=int(atm_distance),
            selected_leg=selected,
            required=selected,
        )

    def _blocked(
        self,
        symbol: str,
        state: UniverseReadinessState,
        reasons: tuple[str, ...],
        started: float,
        *,
        nearest_expiry: date | None = None,
        selected_expiry: date | None = None,
        strikes: Iterable[float] = (),
    ) -> InstrumentUniverseSnapshot:
        return InstrumentUniverseSnapshot(
            symbol=symbol,
            readiness_state=state.value,
            reason_codes=reasons,
            snapshot_version=self._snapshot_version(symbol, selected_expiry, 0),
            created_at=datetime.now().isoformat(timespec="milliseconds"),
            nearest_expiry=nearest_expiry.isoformat() if nearest_expiry else "",
            selected_expiry=selected_expiry.isoformat() if selected_expiry else "",
            strike_range=tuple(float(x) for x in strikes),
            missing_instrument_diagnostics=reasons,
            scan_time_instrument_resolve_calls=0,
            universe_build_ms=round((time.perf_counter() - started) * 1000.0, 3),
            subscription_health_status="NOT_READY",
        )

    def _selected_atm(self, strikes: list[float], spot_price: float | None) -> float | None:
        if spot_price is None:
            return None
        try:
            spot = float(spot_price)
        except Exception:
            return None
        return min(strikes, key=lambda strike: abs(float(strike) - spot))

    def _range_around_atm(self, strikes: list[float], atm: float, window: int) -> list[float]:
        try:
            idx = strikes.index(float(atm))
        except ValueError:
            return []
        lo = max(0, idx - window)
        hi = min(len(strikes), idx + window + 1)
        return strikes[lo:hi]

    def _strike_spacing(self, strikes: list[float]) -> float | None:
        diffs = sorted({round(strikes[i + 1] - strikes[i], 6) for i in range(len(strikes) - 1) if strikes[i + 1] > strikes[i]})
        return diffs[0] if diffs else None

    def _token_warnings(self, records: Iterable[InstrumentRecord]) -> tuple[str, ...]:
        by_token: dict[int, set[str]] = {}
        for rec in records:
            by_token.setdefault(int(rec.instrument_token), set()).add(rec.tradingsymbol)
        warnings = [
            f"REUSED_TOKEN:{token}:{','.join(sorted(symbols))}"
            for token, symbols in by_token.items()
            if token and len(symbols) > 1
        ]
        return tuple(warnings)

    def _next_expiry(self, expiries: list[date], selected_expiry: date) -> str:
        try:
            idx = expiries.index(selected_expiry)
        except ValueError:
            return ""
        return expiries[idx + 1].isoformat() if idx + 1 < len(expiries) else ""

    def _snapshot_version(self, symbol: str, expiry: date | None, contract_count: int) -> str:
        expiry_part = expiry.isoformat() if expiry else "NO_EXPIRY"
        return f"{symbol}:{self.exchange}:{expiry_part}:contracts={contract_count}:records={len(getattr(self.master, 'records', []) or [])}"


def _normalize_symbol(symbol: Any) -> str:
    text = str(symbol or "").strip().upper().replace(" ", "")
    return "BANKNIFTY" if text == "NIFTYBANK" else text


def _format_strike(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else str(value)
