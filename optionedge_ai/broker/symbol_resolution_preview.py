from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any, Dict, Iterable, List, Mapping, Optional

from .instrument_master import InstrumentRecord, KiteInstrumentMaster


SUPPORTED_PREVIEW_SYMBOLS = {"NIFTY", "BANKNIFTY"}


@dataclass(frozen=True)
class PreviewLeg:
    strike: float
    option_type: str
    tradingsymbol: str
    instrument_token: int
    lot_size: int
    tick_size: float
    expiry: str
    exchange: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class BrokerSymbolResolutionPreview:
    symbol: str
    readiness_state: str
    resolved_underlying: str
    selected_expiry: str
    nearest_expiry: str
    next_expiry: str
    selected_atm: float | None
    strike_range: List[float] = field(default_factory=list)
    strike_spacing: float | None = None
    lot_size: int | None = None
    tick_size: float | None = None
    ce_symbols: List[PreviewLeg] = field(default_factory=list)
    pe_symbols: List[PreviewLeg] = field(default_factory=list)
    missing_instrument_diagnostics: List[str] = field(default_factory=list)
    stale_or_reused_token_warnings: List[str] = field(default_factory=list)
    universe_version: str = ""
    heavy_resolution_in_hot_path: bool = False

    def to_dict(self) -> Dict[str, Any]:
        out = asdict(self)
        out["ce_symbols"] = [x.to_dict() for x in self.ce_symbols]
        out["pe_symbols"] = [x.to_dict() for x in self.pe_symbols]
        return out


class BrokerSymbolResolutionPreviewService:
    def __init__(self, master: KiteInstrumentMaster, *, exchange: str = "NFO") -> None:
        self.master = master
        self.exchange = exchange
        self._universe_cache: Dict[str, Dict[str, Any]] = {}
        self._records_loaded = 0

    def prebuild(self, symbols: Iterable[str] = ("NIFTY", "BANKNIFTY")) -> Dict[str, Any]:
        if not getattr(self.master, "records", None):
            self._records_loaded = self.master.load_from_cache()
        else:
            self._records_loaded = len(self.master.records)
        self._universe_cache.clear()
        for symbol in symbols:
            normalized = self._normalize_symbol(symbol)
            if normalized in SUPPORTED_PREVIEW_SYMBOLS:
                self._universe_cache[normalized] = self._build_universe(normalized)
        return {
            "status": "READY" if self._universe_cache else "NO_SUPPORTED_UNIVERSE",
            "symbols": sorted(self._universe_cache),
            "records_loaded": self._records_loaded,
            "heavy_resolution_in_hot_path": False,
        }

    def preview(
        self,
        symbol: str,
        *,
        spot_price: float | None = None,
        expiry: str | None = None,
        strike_window: int = 5,
    ) -> BrokerSymbolResolutionPreview:
        normalized = self._normalize_symbol(symbol)
        if normalized not in SUPPORTED_PREVIEW_SYMBOLS:
            return self._blocked(normalized, ["UNSUPPORTED_SYMBOL_PREVIEW_SCOPE"])
        if normalized not in self._universe_cache:
            self.prebuild((normalized,))
        universe = self._universe_cache.get(normalized) or {}
        if not universe.get("records"):
            return self._blocked(normalized, ["NO_PREBUILT_INSTRUMENT_UNIVERSE"])

        expiries: list[date] = list(universe.get("expiries") or [])
        selected_expiry = self._parse_expiry(expiry) if expiry else (expiries[0] if expiries else None)
        if selected_expiry not in expiries:
            return self._blocked(normalized, [f"EXPIRY_NOT_FOUND:{expiry or 'AUTO'}"])
        next_expiry = ""
        if selected_expiry in expiries:
            idx = expiries.index(selected_expiry)
            if idx + 1 < len(expiries):
                next_expiry = expiries[idx + 1].isoformat()

        records = [r for r in universe["records"] if r.expiry == selected_expiry and r.instrument_type in {"CE", "PE"}]
        strikes = sorted({float(r.strike) for r in records if float(r.strike or 0) > 0})
        spacing = self._strike_spacing(strikes)
        diagnostics: list[str] = []
        if not strikes:
            diagnostics.append("NO_STRIKES_FOR_SELECTED_EXPIRY")
        if spacing is None:
            diagnostics.append("STRIKE_SPACING_NOT_DERIVED_FROM_UNIVERSE")
        atm = self._selected_atm(strikes, spot_price)
        if atm is None:
            diagnostics.append("ATM_NOT_AVAILABLE_WITHOUT_SPOT_OR_STRIKES")
        strike_range = self._range_around_atm(strikes, atm, max(1, int(strike_window or 1)))
        by_key = {(float(r.strike), r.instrument_type): r for r in records}
        ce_legs: list[PreviewLeg] = []
        pe_legs: list[PreviewLeg] = []
        for strike in strike_range:
            for option_type, bucket in (("CE", ce_legs), ("PE", pe_legs)):
                rec = by_key.get((float(strike), option_type))
                if rec is None:
                    diagnostics.append(f"MISSING_{option_type}:{_format_strike(strike)}")
                    continue
                bucket.append(self._leg(rec))
        warnings = self._token_warnings(records)
        readiness = "READY"
        if diagnostics:
            readiness = "PARTIAL" if ce_legs or pe_legs else "BLOCKED"
        if warnings and readiness == "READY":
            readiness = "WARN"
        first = (ce_legs or pe_legs or [None])[0]
        return BrokerSymbolResolutionPreview(
            symbol=normalized,
            readiness_state=readiness,
            resolved_underlying=normalized,
            selected_expiry=selected_expiry.isoformat() if selected_expiry else "",
            nearest_expiry=expiries[0].isoformat() if expiries else "",
            next_expiry=next_expiry,
            selected_atm=atm,
            strike_range=strike_range,
            strike_spacing=spacing,
            lot_size=first.lot_size if first else None,
            tick_size=first.tick_size if first else None,
            ce_symbols=ce_legs,
            pe_symbols=pe_legs,
            missing_instrument_diagnostics=list(dict.fromkeys(diagnostics)),
            stale_or_reused_token_warnings=warnings,
            universe_version=self._universe_version(normalized),
            heavy_resolution_in_hot_path=False,
        )

    def _build_universe(self, symbol: str) -> Dict[str, Any]:
        today = date.today()
        aliases = set(KiteInstrumentMaster._underlying_aliases(symbol))
        records = [
            r
            for r in self.master.records
            if r.exchange == self.exchange
            and r.expiry is not None
            and r.expiry >= today
            and r.instrument_type in {"CE", "PE"}
            and (r.name.upper() in aliases or any(r.tradingsymbol.upper().startswith(a) for a in aliases))
        ]
        expiries = sorted({r.expiry for r in records if r.expiry is not None})
        return {"records": records, "expiries": expiries}

    def _blocked(self, symbol: str, diagnostics: List[str]) -> BrokerSymbolResolutionPreview:
        return BrokerSymbolResolutionPreview(
            symbol=symbol,
            readiness_state="BLOCKED",
            resolved_underlying=symbol,
            selected_expiry="",
            nearest_expiry="",
            next_expiry="",
            selected_atm=None,
            missing_instrument_diagnostics=diagnostics,
            universe_version=self._universe_version(symbol),
            heavy_resolution_in_hot_path=False,
        )

    def _leg(self, rec: InstrumentRecord) -> PreviewLeg:
        return PreviewLeg(
            strike=float(rec.strike),
            option_type=rec.instrument_type,
            tradingsymbol=rec.tradingsymbol,
            instrument_token=int(rec.instrument_token),
            lot_size=int(rec.lot_size),
            tick_size=float(rec.tick_size),
            expiry=rec.expiry.isoformat() if rec.expiry else "",
            exchange=rec.exchange,
        )

    def _token_warnings(self, records: List[InstrumentRecord]) -> List[str]:
        by_token: Dict[int, set[str]] = {}
        for rec in records:
            by_token.setdefault(int(rec.instrument_token), set()).add(rec.tradingsymbol)
        warnings = []
        for token, symbols in by_token.items():
            if token and len(symbols) > 1:
                warnings.append(f"REUSED_TOKEN:{token}:{','.join(sorted(symbols))}")
        return warnings

    def _selected_atm(self, strikes: List[float], spot_price: float | None) -> Optional[float]:
        if not strikes:
            return None
        if spot_price is None:
            return None
        try:
            spot = float(spot_price)
        except Exception:
            return None
        return min(strikes, key=lambda strike: abs(float(strike) - spot))

    def _range_around_atm(self, strikes: List[float], atm: float | None, window: int) -> List[float]:
        if not strikes or atm is None:
            return []
        try:
            idx = strikes.index(float(atm))
        except ValueError:
            return []
        lo = max(0, idx - window)
        hi = min(len(strikes), idx + window + 1)
        return strikes[lo:hi]

    def _strike_spacing(self, strikes: List[float]) -> Optional[float]:
        diffs = sorted({round(strikes[i + 1] - strikes[i], 6) for i in range(len(strikes) - 1) if strikes[i + 1] > strikes[i]})
        return diffs[0] if diffs else None

    def _universe_version(self, symbol: str) -> str:
        return f"{symbol}:{self.exchange}:records={self._records_loaded}"

    def _normalize_symbol(self, symbol: Any) -> str:
        text = str(symbol or "").strip().upper().replace(" ", "")
        if text == "NIFTYBANK":
            return "BANKNIFTY"
        return text

    def _parse_expiry(self, value: str | None) -> Optional[date]:
        return KiteInstrumentMaster._parse_expiry(value)


def _format_strike(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else str(value)
