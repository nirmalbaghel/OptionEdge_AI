from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Dict, Any


class DbStore:
    """Append-only SQLite log store for generic OptionEdge logs.

    This is intentionally schema-flexible: every normalized log record is stored
    as JSON plus its mandatory identifiers. Trade-specific relational storage is
    handled separately by `SqliteTradeAuditStore`.
    """

    def __init__(self, url: str):
        self.url = url
        self.path = self._path_from_url(url)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def append(self, category: str, record: Dict[str, Any]) -> Path:
        payload = self._json(record)
        with self._connect() as con:
            con.execute(
                """
                INSERT INTO log_records(
                    logged_at, category, schema_version, decision_id, trade_id,
                    snapshot_id, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    datetime.now().isoformat(),
                    category,
                    str(record.get("schema_version", "")),
                    str(record.get("decision_id", "NO_DECISION")),
                    str(record.get("trade_id", "NO_TRADE")),
                    str(record.get("snapshot_id", "NO_SNAPSHOT")),
                    payload,
                ),
            )
        return self.path

    def _init_schema(self) -> None:
        with self._connect() as con:
            con.execute("PRAGMA journal_mode=WAL")
            con.execute("PRAGMA synchronous=NORMAL")
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS log_records (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    logged_at TEXT NOT NULL,
                    category TEXT NOT NULL,
                    schema_version TEXT NOT NULL,
                    decision_id TEXT NOT NULL,
                    trade_id TEXT NOT NULL,
                    snapshot_id TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                )
                """
            )
            con.execute("CREATE INDEX IF NOT EXISTS idx_log_records_category_time ON log_records(category, logged_at)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_log_records_decision ON log_records(decision_id)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_log_records_trade ON log_records(trade_id)")

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.path)
        con.row_factory = sqlite3.Row
        return con

    def _path_from_url(self, url: str) -> Path:
        if url.startswith("sqlite:///"):
            return Path(url.replace("sqlite:///", "", 1))
        if url.startswith("sqlite://"):
            return Path(url.replace("sqlite://", "", 1))
        return Path(url)

    def _json(self, record: Dict[str, Any]) -> str:
        return json.dumps(record, default=str, ensure_ascii=False, sort_keys=True)
