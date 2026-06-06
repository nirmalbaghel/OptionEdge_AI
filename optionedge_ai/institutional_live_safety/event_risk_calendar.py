from __future__ import annotations

import csv
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List

from .models import first


class EventRiskCalendar:
    """Loads local event-risk calendar rows and merges runtime manual events.

    Supported CSV columns: date,time,event,severity,market_impact,notes,symbol.
    This avoids silent internet dependency while allowing reliable production use.
    """

    HIGH_TERMS = ("RBI", "FED", "CPI", "INFLATION", "ELECTION", "BUDGET", "POLICY", "EXPIRY", "GAMMA", "GAP")

    def __init__(self, config: Dict[str, Any] | None = None):
        cfg = config or {}
        self.paths = [Path(p) for p in cfg.get("calendar_paths", ["data/events/event_calendar.csv", "data/events/manual_events.csv"])]
        self.lookahead_minutes = int(cfg.get("lookahead_minutes", 90))
        self.high_severity_values = {str(x).upper() for x in cfg.get("high_severity_values", ["HIGH", "CRITICAL", "RED"])}

    def evaluate(self, manual_events: Iterable[Dict[str, Any]], candidates: Iterable[Dict[str, Any]], symbol: str = "ALL", selected_date: str | None = None) -> Dict[str, Any]:
        rows = self._load_rows() + [r for r in manual_events if isinstance(r, dict)]
        if selected_date:
            rows = [r for r in rows if str(first(r.get("date"), r.get("timestamp"), r.get("event_date"), default=""))[:10] in {"", selected_date}]
        relevant = [r for r in rows if self._match_symbol(r, symbol) and self._is_risk(r)]
        cand_text = " ".join(str(x) for x in list(candidates)[-50:]).upper()
        flags = sorted({term for term in self.HIGH_TERMS if term in cand_text or any(term in str(r).upper() for r in relevant)})
        status = "BLOCK" if any(x in flags for x in ("RBI", "FED", "CPI", "BUDGET", "ELECTION")) else "WARN" if flags or relevant else "PASS"
        return {
            "status": status,
            "symbol": symbol,
            "event_count": len(relevant),
            "event_flags": ", ".join(flags) if flags else "None",
            "action": "Avoid fresh option entries near major event risk." if status in {"BLOCK", "WARN"} else "No high-impact event risk found for selected context.",
            "events": relevant[:20],
        }

    def _load_rows(self) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for path in self.paths:
            if not path.exists():
                continue
            try:
                with path.open("r", encoding="utf-8-sig", newline="") as f:
                    out.extend(dict(r) for r in csv.DictReader(f))
            except Exception:
                continue
        return out

    def _match_symbol(self, row: Dict[str, Any], symbol: str) -> bool:
        if not symbol or symbol.upper() == "ALL":
            return True
        row_sym = str(first(row.get("symbol"), row.get("instrument"), row.get("underlying"), default="")).upper()
        return not row_sym or row_sym == symbol.upper() or row_sym == "ALL"

    def _is_risk(self, row: Dict[str, Any]) -> bool:
        text = " ".join(str(v) for v in row.values()).upper()
        sev = str(first(row.get("severity"), row.get("market_impact"), default="")).upper()
        return sev in self.high_severity_values or any(t in text for t in self.HIGH_TERMS)
