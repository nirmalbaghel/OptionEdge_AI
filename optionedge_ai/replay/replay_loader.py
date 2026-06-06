from __future__ import annotations

import csv
import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional


@dataclass(frozen=True)
class ReplayRecord:
    timestamp: str
    source: str
    record_type: str
    payload: Dict[str, Any]


@dataclass
class ReplayDataset:
    generated_at: str = field(default_factory=lambda: datetime.now().isoformat())
    records: List[ReplayRecord] = field(default_factory=list)

    def sorted_records(self) -> List[ReplayRecord]:
        return sorted(self.records, key=lambda r: r.timestamp or "")


class ReplayLoader:
    """Load CSV/SQLite audit logs into a deterministic replay dataset.

    This loader is intentionally read-only and broker-independent. It helps verify
    that historical decisions, trades and learning rows can be replayed/reviewed
    without touching live Kite APIs or placing orders.
    """

    def from_csv_directory(self, base_path: str | Path = "data/logs") -> ReplayDataset:
        base = Path(base_path)
        dataset = ReplayDataset()
        if not base.exists():
            return dataset
        for path in sorted(base.rglob("*.csv")):
            record_type = path.parent.name or path.stem
            with path.open("r", encoding="utf-8", newline="") as f:
                for row in csv.DictReader(f):
                    dataset.records.append(ReplayRecord(
                        timestamp=str(row.get("timestamp") or row.get("created_at") or row.get("event_time") or ""),
                        source=str(path),
                        record_type=record_type,
                        payload=dict(row),
                    ))
        return dataset

    def from_trade_db(self, db_url_or_path: str = "sqlite:///data/optionedge_ai.db") -> ReplayDataset:
        path = self._path_from_url(db_url_or_path)
        dataset = ReplayDataset()
        if not path.exists():
            return dataset
        with sqlite3.connect(path) as con:
            con.row_factory = sqlite3.Row
            for table in ("trade_audit", "trade_events", "trade_decision_context", "trade_learning_features"):
                if not self._table_exists(con, table):
                    continue
                order_col = "event_time" if table == "trade_events" else "created_at"
                if not self._column_exists(con, table, order_col):
                    order_col = "rowid"
                rows = con.execute(f"SELECT * FROM {table} ORDER BY {order_col}").fetchall()
                for row in rows:
                    payload = dict(row)
                    dataset.records.append(ReplayRecord(
                        timestamp=str(payload.get("event_time") or payload.get("created_at") or payload.get("updated_at") or ""),
                        source=str(path),
                        record_type=table,
                        payload=payload,
                    ))
        return dataset

    def export_jsonl(self, dataset: ReplayDataset, path: str | Path = "data/replay/replay_dataset.jsonl") -> Path:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", encoding="utf-8") as f:
            for record in dataset.sorted_records():
                f.write(json.dumps(record.__dict__, default=str) + "\n")
        return out

    def iter_records(self, dataset: ReplayDataset, record_type: Optional[str] = None) -> Iterator[ReplayRecord]:
        for record in dataset.sorted_records():
            if record_type is None or record.record_type == record_type:
                yield record

    def _path_from_url(self, url: str) -> Path:
        return Path(url.replace("sqlite:///", ""))

    def _table_exists(self, con: sqlite3.Connection, table: str) -> bool:
        return con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone() is not None

    def _column_exists(self, con: sqlite3.Connection, table: str, column: str) -> bool:
        rows = con.execute(f"PRAGMA table_info({table})").fetchall()
        return any(r[1] == column for r in rows)
