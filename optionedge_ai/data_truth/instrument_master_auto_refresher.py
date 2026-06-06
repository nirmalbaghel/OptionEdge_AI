from __future__ import annotations

from pathlib import Path
from datetime import datetime
from typing import Any, Dict, List

from optionedge_ai.data_truth.models import DataTruthCheck


class InstrumentMasterAutoRefresher:
    """Fail-closed instrument-master freshness guard for dynamic lot size safety."""

    def __init__(self, settings: Any = None):
        self.settings = settings
        self.cache_path = Path(str(self._get("broker.instrument_cache_path", "data/instruments/kite_instruments.csv")))
        self.max_age_minutes = float(self._get("broker.instrument_master_max_age_minutes", 1440))
        self.auto_refresh = bool(self._get("broker.auto_refresh_instruments_if_stale", True))
        self.block_when_stale = bool(self._get("broker.block_trading_when_instrument_master_stale", True))

    def ensure_fresh(self, broker: Any = None) -> DataTruthCheck:
        reasons: List[str] = []
        diagnostics: Dict[str, Any] = {"cache_path": str(self.cache_path), "auto_refresh": self.auto_refresh, "max_age_minutes": self.max_age_minutes}
        if not self.cache_path.exists():
            reasons.append("INSTRUMENT_MASTER_CACHE_MISSING")
        else:
            age_minutes = (datetime.now().timestamp() - self.cache_path.stat().st_mtime) / 60.0
            diagnostics["age_minutes"] = round(age_minutes, 2)
            if age_minutes > self.max_age_minutes:
                reasons.append(f"INSTRUMENT_MASTER_STALE:{age_minutes:.1f}m>{self.max_age_minutes:.1f}m")
        records_loaded = len(getattr(getattr(broker, "instrument_master", None), "records", []) or []) if broker is not None else 0
        diagnostics["records_loaded"] = records_loaded
        if records_loaded <= 0:
            reasons.append("INSTRUMENT_MASTER_RECORDS_NOT_LOADED")
        if reasons and self.auto_refresh and broker is not None and hasattr(broker, "refresh_instruments"):
            try:
                refresh = broker.refresh_instruments()
                diagnostics["refresh_attempt"] = refresh
                reasons = []
                if not self.cache_path.exists():
                    reasons.append("INSTRUMENT_MASTER_REFRESH_FAILED_CACHE_MISSING")
                else:
                    age_minutes = (datetime.now().timestamp() - self.cache_path.stat().st_mtime) / 60.0
                    diagnostics["age_minutes_after_refresh"] = round(age_minutes, 2)
                    if age_minutes > self.max_age_minutes:
                        reasons.append(f"INSTRUMENT_MASTER_STILL_STALE:{age_minutes:.1f}m>{self.max_age_minutes:.1f}m")
                records_loaded = len(getattr(getattr(broker, "instrument_master", None), "records", []) or [])
                diagnostics["records_loaded_after_refresh"] = records_loaded
                if records_loaded <= 0:
                    reasons.append("INSTRUMENT_MASTER_REFRESH_LOADED_ZERO_RECORDS")
            except Exception as exc:
                diagnostics["refresh_error"] = repr(exc)
                reasons.append("INSTRUMENT_MASTER_REFRESH_FAILED")
        approved = not reasons or not self.block_when_stale
        severity = "INFO" if approved and not reasons else ("WARN" if approved else "BLOCK")
        score = 100.0 if not reasons else (55.0 if approved else 0.0)
        return DataTruthCheck("instrument_master_auto_refresher", approved, "PASS" if approved else "BLOCK", severity, score, "Instrument master fresh" if not reasons else "; ".join(reasons), diagnostics | {"reasons": reasons})

    def _get(self, key: str, default: Any = None) -> Any:
        return getattr(self.settings, "get", lambda k, d=None: d)(key, default)
