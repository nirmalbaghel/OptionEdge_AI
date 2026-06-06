from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict


@dataclass(frozen=True)
class InstrumentFreshnessResult:
    timestamp: str
    approved: bool
    status: str
    cache_path: str
    age_minutes: float
    records_loaded: int
    refreshed: bool
    reason: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class InstrumentMasterFreshnessGuard:
    """Ensures dynamic lot-size source is fresh before trading."""

    def __init__(self, settings: Any = None):
        self.settings = settings
        self.max_age_minutes = float(self._get("broker.instrument_master_max_age_minutes", 1440))
        self.auto_refresh = bool(self._get("broker.auto_refresh_instruments_if_stale", True))
        self.exchange = str(self._get("broker.instrument_exchange", "NFO"))

    def ensure_fresh(self, broker: Any) -> InstrumentFreshnessResult:
        master = getattr(broker, "instrument_master", None)
        if master is None:
            return self._result(False, "UNAVAILABLE", "", -1, 0, False, "Broker instrument master unavailable")
        cache_path = str(getattr(master, "cache_path", "data/instruments/kite_instruments.csv"))
        records = len(getattr(master, "records", []) or [])
        age = self._age_minutes(cache_path)
        stale = age < 0 or age > self.max_age_minutes or records <= 0
        refreshed = False
        reason = "Instrument master fresh"
        if stale and self.auto_refresh and hasattr(broker, "refresh_instruments"):
            try:
                broker.refresh_instruments()
                try:
                    master.load_from_cache()
                except Exception:
                    pass
                refreshed = True
                records = len(getattr(master, "records", []) or [])
                age = self._age_minutes(cache_path)
                stale = age < 0 or age > self.max_age_minutes or records <= 0
                reason = "Instrument master auto-refreshed" if not stale else "Instrument master refresh attempted but cache still stale/empty"
            except Exception as exc:
                reason = f"Instrument master auto-refresh failed: {exc!r}"
        approved = not stale
        return self._result(approved, "FRESH" if approved else "STALE_BLOCK", cache_path, age, records, refreshed, reason)

    def _age_minutes(self, path: str) -> float:
        try:
            p = Path(path)
            if not p.exists():
                return -1.0
            return round((datetime.now() - datetime.fromtimestamp(p.stat().st_mtime)).total_seconds() / 60.0, 2)
        except Exception:
            return -1.0

    @staticmethod
    def _result(approved: bool, status: str, path: str, age: float, records: int, refreshed: bool, reason: str) -> InstrumentFreshnessResult:
        return InstrumentFreshnessResult(datetime.now().isoformat(), approved, status, path, age, records, refreshed, reason)

    def _get(self, key: str, default: Any = None) -> Any:
        return getattr(self.settings, "get", lambda k, d=None: d)(key, default)
