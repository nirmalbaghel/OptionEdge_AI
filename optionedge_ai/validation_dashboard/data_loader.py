from __future__ import annotations

import csv
import json
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional


@dataclass
class DashboardDataset:
    """Normalized validation input dataset."""
    source: str
    db_path: Optional[Path] = None
    trades: List[Dict[str, Any]] = field(default_factory=list)
    learning: List[Dict[str, Any]] = field(default_factory=list)
    decisions: List[Dict[str, Any]] = field(default_factory=list)
    alerts: List[Dict[str, Any]] = field(default_factory=list)
    executions: List[Dict[str, Any]] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)


class ValidationDataLoader:
    """Loads validation data from SQLite first and CSV logs as fallback."""

    def __init__(self, db_url: str, csv_base_path: str = "data/logs"):
        self.db_path = self._path_from_url(db_url)
        self.csv_base_path = Path(csv_base_path)

    def load(self, start: str | None = None, end: str | None = None, mode: str | None = None, instrument: str | None = None) -> DashboardDataset:
        dataset = DashboardDataset(source="sqlite", db_path=self.db_path)
        if self.db_path.exists():
            self._load_sqlite(dataset, start, end, mode, instrument)
        else:
            dataset.warnings.append(f"SQLite DB not found: {self.db_path}. Falling back to CSV logs if available.")
        self._load_csv_fallback(dataset, start, end, mode, instrument)
        if not dataset.trades:
            dataset.warnings.append("No trade records found. Run PAPER/SHADOW trades first, then regenerate dashboard.")
        return dataset

    def _load_sqlite(self, dataset: DashboardDataset, start: str | None, end: str | None, mode: str | None, instrument: str | None) -> None:
        with sqlite3.connect(dataset.db_path) as con:
            con.row_factory = sqlite3.Row
            tables = self._tables(con)
            if "trade_audit" in tables:
                dataset.trades = self._query_trade_audit(con, start, end, mode, instrument)
            else:
                dataset.warnings.append("SQLite table trade_audit not found; trade metrics will use CSV fallback only.")
            if "trade_learning_features" in tables:
                dataset.learning = self._query_table(con, "trade_learning_features", start, end, mode, instrument)
            if "log_records" in tables:
                dataset.decisions = self._query_log_records(con, "decisions", start, end)
                dataset.executions = self._query_log_records(con, "executions", start, end)
                dataset.alerts = self._query_log_records(con, "alerts", start, end) + self._query_log_records(con, "alert_audit", start, end)
            if "alert_audit" in tables:
                dataset.alerts.extend(self._query_alert_audit(con, start, end))

    def _query_trade_audit(self, con: sqlite3.Connection, start: str | None, end: str | None, mode: str | None, instrument: str | None) -> List[Dict[str, Any]]:
        where: List[str] = []
        params: List[Any] = []
        if start:
            where.append("trade_date >= ?")
            params.append(start)
        if end:
            where.append("trade_date <= ?")
            params.append(end)
        if mode:
            where.append("UPPER(mode) = ?")
            params.append(mode.upper())
        if instrument:
            where.append("UPPER(instrument) = ?")
            params.append(instrument.upper())
        sql = "SELECT * FROM trade_audit"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY created_at ASC"
        return [self._row_to_dict(r) for r in con.execute(sql, params)]

    def _query_table(self, con: sqlite3.Connection, table: str, start: str | None, end: str | None, mode: str | None, instrument: str | None) -> List[Dict[str, Any]]:
        cols = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
        where: List[str] = []
        params: List[Any] = []
        if start and "created_at" in cols:
            where.append("substr(created_at,1,10) >= ?")
            params.append(start)
        if end and "created_at" in cols:
            where.append("substr(created_at,1,10) <= ?")
            params.append(end)
        if mode and "mode" in cols:
            where.append("UPPER(mode) = ?")
            params.append(mode.upper())
        if instrument and "instrument" in cols:
            where.append("UPPER(instrument) = ?")
            params.append(instrument.upper())
        sql = f"SELECT * FROM {table}"
        if where:
            sql += " WHERE " + " AND ".join(where)
        return [self._row_to_dict(r) for r in con.execute(sql, params)]

    def _query_log_records(self, con: sqlite3.Connection, category: str, start: str | None, end: str | None) -> List[Dict[str, Any]]:
        where = ["category = ?"]
        params: List[Any] = [category]
        if start:
            where.append("substr(logged_at,1,10) >= ?")
            params.append(start)
        if end:
            where.append("substr(logged_at,1,10) <= ?")
            params.append(end)
        rows = []
        sql = "SELECT * FROM log_records WHERE " + " AND ".join(where) + " ORDER BY logged_at ASC"
        for row in con.execute(sql, params):
            d = self._row_to_dict(row)
            payload = self._parse_json(d.get("payload_json"))
            rows.append(payload if isinstance(payload, dict) else d)
        return rows

    def _query_alert_audit(self, con: sqlite3.Connection, start: str | None, end: str | None) -> List[Dict[str, Any]]:
        where: List[str] = []
        params: List[Any] = []
        if start:
            where.append("substr(created_at,1,10) >= ?")
            params.append(start)
        if end:
            where.append("substr(created_at,1,10) <= ?")
            params.append(end)
        sql = "SELECT * FROM alert_audit"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY created_at ASC"
        return [self._row_to_dict(r) for r in con.execute(sql, params)]

    def _load_csv_fallback(self, dataset: DashboardDataset, start: str | None, end: str | None, mode: str | None, instrument: str | None) -> None:
        if not dataset.trades:
            trades = [t for t in self._read_csv_category("trades") if self._record_matches(t, start, end, mode, instrument)]
            if trades:
                dataset.source = "csv"
                dataset.trades = trades
                dataset.warnings.append("Using CSV trades fallback. SQLite trade_audit is preferred for full validation quality.")
        for category, attr in (("learning", "learning"), ("decisions", "decisions"), ("executions", "executions"), ("alerts", "alerts")):
            if not getattr(dataset, attr):
                setattr(dataset, attr, [r for r in self._read_csv_category(category) if self._record_matches(r, start, end, None, instrument)])

    def _read_csv_category(self, category: str) -> List[Dict[str, Any]]:
        folder = self.csv_base_path / category
        if not folder.exists():
            return []
        rows: List[Dict[str, Any]] = []
        for path in sorted(folder.glob("*.csv")):
            try:
                with path.open("r", encoding="utf-8", newline="") as fh:
                    rows.extend(dict(row) for row in csv.DictReader(fh))
            except Exception as exc:
                rows.append({"_load_error": str(exc), "_path": str(path)})
        return rows

    def _record_matches(self, record: Dict[str, Any], start: str | None, end: str | None, mode: str | None, instrument: str | None) -> bool:
        dt = str(record.get("trade_date") or record.get("timestamp") or record.get("created_at") or record.get("logged_at") or "")[:10]
        if start and dt and dt < start:
            return False
        if end and dt and dt > end:
            return False
        if mode and str(record.get("mode", "")).upper() != mode.upper():
            return False
        if instrument and str(record.get("instrument", "")).upper() != instrument.upper():
            return False
        return True

    def _tables(self, con: sqlite3.Connection) -> set[str]:
        return {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}

    def _row_to_dict(self, row: sqlite3.Row) -> Dict[str, Any]:
        return {k: row[k] for k in row.keys()}

    def _parse_json(self, value: Any) -> Any:
        if not value or not isinstance(value, str):
            return value
        try:
            return json.loads(value)
        except Exception:
            return value

    def _path_from_url(self, url: str) -> Path:
        if url.startswith("sqlite:///"):
            return Path(url.replace("sqlite:///", "", 1))
        if url.startswith("sqlite://"):
            return Path(url.replace("sqlite://", "", 1))
        return Path(url)
