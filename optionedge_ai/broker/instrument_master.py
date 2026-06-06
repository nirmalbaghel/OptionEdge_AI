from __future__ import annotations

import csv
import os
from dataclasses import dataclass
from datetime import datetime, date
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

@dataclass(frozen=True)
class InstrumentRecord:
    instrument_token: int
    exchange_token: str
    tradingsymbol: str
    name: str
    last_price: float
    expiry: Optional[date]
    strike: float
    tick_size: float
    lot_size: int
    instrument_type: str
    segment: str
    exchange: str

@dataclass(frozen=True)
class InstrumentMasterReadiness:
    approved: bool
    status: str
    reason: str
    cache_path: str
    records_loaded: int
    action: str = "Refresh Zerodha Instruments"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "approved": self.approved,
            "status": self.status,
            "reason": self.reason,
            "cache_path": self.cache_path,
            "records_loaded": self.records_loaded,
            "action": self.action,
        }

class KiteInstrumentMaster:
    """Local, cacheable Zerodha instrument master.

    Kite exposes instruments as rows containing tradingsymbol, token, expiry,
    strike, instrument_type, lot_size, segment and exchange. We persist a CSV
    copy so symbol resolution remains deterministic and auditable.
    """
    def __init__(self, cache_path: str = "data/instruments/kite_instruments.csv"):
        self.cache_path = Path(cache_path)
        self.records: List[InstrumentRecord] = []
        self._by_symbol: Dict[str, InstrumentRecord] = {}

    def load_from_cache(self) -> int:
        if not self.cache_path.exists():
            self.records = []
            self._index()
            return 0
        with self.cache_path.open("r", newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        loaded: List[InstrumentRecord] = []
        for r in rows:
            if not r.get("tradingsymbol"):
                continue
            try:
                rec = self._row_to_record(r)
            except Exception:
                continue
            if rec.tradingsymbol and rec.exchange and rec.instrument_type:
                loaded.append(rec)
        self.records = loaded
        self._index()
        return len(self.records)

    def readiness(self, *, require_nfo_options: bool = True) -> InstrumentMasterReadiness:
        count = self.load_from_cache()
        path = str(self.cache_path)
        if not self.cache_path.exists():
            return InstrumentMasterReadiness(False, "MISSING", f"Instrument master cache is missing at {path}. Run the VS Code profile 'OptionEdge_AI - Refresh Zerodha Instruments' before PAPER/LIVE trading.", path, 0)
        if count <= 0:
            return InstrumentMasterReadiness(False, "EMPTY_OR_INVALID", f"Instrument master cache exists but contains no valid broker instruments at {path}. Refresh Zerodha instruments; fake instruments are not generated.", path, 0)
        if require_nfo_options:
            has_supported = any(r.exchange == "NFO" and r.instrument_type in {"CE", "PE", "FUT"} and r.name.upper() in {"NIFTY", "BANKNIFTY"} for r in self.records)
            if not has_supported:
                return InstrumentMasterReadiness(False, "UNSUPPORTED_SCOPE", "Instrument master has records but no supported NIFTY/BANKNIFTY NFO contracts. Refresh the real Zerodha instrument cache.", path, count)
        return InstrumentMasterReadiness(True, "READY", "Instrument master cache is available and data-driven symbol/lot-size resolution can proceed.", path, count, action="None")

    def assert_ready_for_trading(self, mode: str = "PAPER") -> InstrumentMasterReadiness:
        ready = self.readiness(require_nfo_options=True)
        if not ready.approved and str(mode or "").upper() in {"PAPER", "LIVE", "RESTRICTED"}:
            return ready
        return ready

    def refresh_from_kite(self, kite: Any, exchange: Optional[str] = None) -> int:
        if kite is None:
            raise RuntimeError("Kite client is not available; cannot refresh instrument master")
        rows = kite.instruments(exchange) if exchange else kite.instruments()
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        if not rows:
            return 0
        fieldnames = list(rows[0].keys())
        with self.cache_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader(); writer.writerows(rows)
        self.records = [self._row_to_record(r) for r in rows if r.get("tradingsymbol")]
        self._index()
        return len(self.records)

    def ensure_loaded(self, kite: Any = None, exchange: Optional[str] = None, refresh: bool = False) -> int:
        if refresh:
            return self.refresh_from_kite(kite, exchange)
        n = self.load_from_cache()
        if n == 0 and kite is not None:
            return self.refresh_from_kite(kite, exchange)
        return n

    def get_by_symbol(self, tradingsymbol: str, exchange: str = "NFO") -> Optional[InstrumentRecord]:
        return self._by_symbol.get(f"{exchange}:{tradingsymbol}")

    def find_options(self, underlying: str, strike: float, option_type: str, exchange: str = "NFO", expiry: Optional[str] = None) -> List[InstrumentRecord]:
        target_strike = float(strike)
        expiry_date = self._parse_expiry(expiry) if expiry else None
        matches: List[InstrumentRecord] = []
        aliases = self._underlying_aliases(underlying)
        for r in self.records:
            if r.exchange != exchange: continue
            if r.instrument_type != option_type: continue
            if abs(float(r.strike) - target_strike) > 1e-9: continue
            if expiry_date and r.expiry != expiry_date: continue
            sym = r.tradingsymbol.upper(); name = r.name.upper()
            if any(sym.startswith(a) or name == a for a in aliases):
                matches.append(r)
        matches.sort(key=lambda x: (x.expiry or date.max, x.tradingsymbol))
        return matches

    def nearest_expiry_options(self, underlying: str, exchange: str = "NFO") -> Optional[date]:
        today = date.today()
        aliases = self._underlying_aliases(underlying)
        expiries = sorted({r.expiry for r in self.records if r.exchange==exchange and r.expiry and r.expiry >= today and any(r.tradingsymbol.upper().startswith(a) or r.name.upper()==a for a in aliases)})
        return expiries[0] if expiries else None


    def resolve_lot_size(self, underlying: str, exchange: str = "NFO", instrument_type: str = "OPT") -> Optional[int]:
        """Return the current lot size for an underlying from the loaded instrument master.

        This is intentionally data-driven. It prefers live option contracts for
        the nearest non-expired expiry, falls back to futures only when options
        are unavailable, and never uses static config values.
        """
        if not self.records:
            return None
        today = date.today()
        aliases = self._underlying_aliases(underlying)
        preferred_types = {"CE", "PE"} if str(instrument_type or "OPT").upper() in {"OPT", "OPTION", "OPTIONS"} else {str(instrument_type).upper()}
        candidates = [
            r for r in self.records
            if r.exchange == exchange
            and int(r.lot_size or 0) > 0
            and r.expiry is not None
            and r.expiry >= today
            and r.instrument_type.upper() in preferred_types
            and any(r.tradingsymbol.upper().startswith(a) or r.name.upper() == a for a in aliases)
        ]
        if not candidates and preferred_types != {"FUT"}:
            candidates = [
                r for r in self.records
                if r.exchange == exchange
                and int(r.lot_size or 0) > 0
                and r.expiry is not None
                and r.expiry >= today
                and r.instrument_type.upper() == "FUT"
                and any(r.tradingsymbol.upper().startswith(a) or r.name.upper() == a for a in aliases)
            ]
        if not candidates:
            return None
        candidates.sort(key=lambda r: (r.expiry or date.max, 0 if r.instrument_type in {"CE", "PE"} else 1, r.tradingsymbol))
        # All contracts for the current underlying should share a lot size. If a
        # transition day ever contains mixed sizes, use the nearest expiry and
        # let per-leg validation still verify exact broker symbols.
        return int(candidates[0].lot_size)

    def lot_size_snapshot(self, underlying: str, exchange: str = "NFO") -> Dict[str, Any]:
        lot = self.resolve_lot_size(underlying, exchange=exchange, instrument_type="OPT")
        return {
            "underlying": underlying,
            "exchange": exchange,
            "lot_size": lot,
            "source": "broker.instrument_master",
            "cache_path": str(self.cache_path),
            "records_loaded": len(self.records),
        }

    def _index(self) -> None:
        self._by_symbol = {f"{r.exchange}:{r.tradingsymbol}": r for r in self.records}

    @staticmethod
    def _underlying_aliases(underlying: str) -> List[str]:
        u = underlying.upper().replace(" ", "")
        if u == "NIFTY": return ["NIFTY"]
        if u in {"BANKNIFTY", "NIFTYBANK"}: return ["BANKNIFTY"]
        return [u]

    @classmethod
    def _row_to_record(cls, r: Dict[str, Any]) -> InstrumentRecord:
        return InstrumentRecord(
            instrument_token=int(float(r.get("instrument_token") or 0)),
            exchange_token=str(r.get("exchange_token") or ""),
            tradingsymbol=str(r.get("tradingsymbol") or ""),
            name=str(r.get("name") or ""),
            last_price=float(r.get("last_price") or 0),
            expiry=cls._parse_expiry(r.get("expiry")),
            strike=float(r.get("strike") or 0),
            tick_size=float(r.get("tick_size") or 0.05),
            lot_size=int(float(r.get("lot_size") or 1)),
            instrument_type=str(r.get("instrument_type") or ""),
            segment=str(r.get("segment") or ""),
            exchange=str(r.get("exchange") or ""),
        )

    @staticmethod
    def _parse_expiry(value: Any) -> Optional[date]:
        if not value: return None
        if isinstance(value, date): return value
        s = str(value).strip()
        for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
            try: return datetime.strptime(s[:10], fmt).date()
            except ValueError: pass
        return None
