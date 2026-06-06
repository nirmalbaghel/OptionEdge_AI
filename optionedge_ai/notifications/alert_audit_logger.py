from __future__ import annotations

import csv
import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable

from .notification_models import NotificationDeliveryResult, NotificationEnvelope


class AlertAuditLogger:
    """Dedicated CSV/SQLite logger for all emitted alerts and delivery results."""

    def __init__(self, enabled: bool, channels: Iterable[str], csv_path: str, db_url: str) -> None:
        self.enabled = enabled
        self.channels = {str(c).upper() for c in channels}
        self.csv_path = Path(csv_path)
        self.db_path = self._path_from_url(db_url)
        if self.enabled and "CSV" in self.channels:
            self.csv_path.mkdir(parents=True, exist_ok=True)
        if self.enabled and "DB" in self.channels:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            self._init_db()

    def log(self, envelope: NotificationEnvelope, results: list[NotificationDeliveryResult], policy_status: str) -> None:
        if not self.enabled:
            return
        row = self._row(envelope, results, policy_status)
        if "CSV" in self.channels:
            self._append_csv(row)
        if "DB" in self.channels:
            self._append_db(row)

    def _row(self, envelope: NotificationEnvelope, results: list[NotificationDeliveryResult], policy_status: str) -> Dict[str, Any]:
        return {
            "logged_at": datetime.now().isoformat(),
            "schema_version": envelope.metadata.get("schema_version", "7.0.0"),
            "alert_id": envelope.alert_id,
            "timestamp": envelope.timestamp,
            "severity": envelope.severity,
            "category": envelope.category,
            "message": envelope.message,
            "decision_id": envelope.decision_id,
            "trade_id": envelope.trade_id,
            "snapshot_id": envelope.snapshot_id,
            "source": envelope.source,
            "policy_status": policy_status,
            "metadata_json": json.dumps(envelope.metadata, default=str, ensure_ascii=False, sort_keys=True),
            "delivery_results_json": json.dumps([r.__dict__ for r in results], default=str, ensure_ascii=False, sort_keys=True),
        }

    def _append_csv(self, row: Dict[str, Any]) -> None:
        day = datetime.now().strftime("%Y-%m-%d")
        path = self.csv_path / f"alert_audit_{day}.csv"
        write_header = not path.exists()
        with path.open("a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(row.keys()))
            if write_header:
                writer.writeheader()
            writer.writerow(row)

    def _append_db(self, row: Dict[str, Any]) -> None:
        with sqlite3.connect(self.db_path) as con:
            con.execute(
                """
                INSERT INTO alert_audit(
                    logged_at, schema_version, alert_id, timestamp, severity, category,
                    message, decision_id, trade_id, snapshot_id, source, policy_status,
                    metadata_json, delivery_results_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    row["logged_at"], row["schema_version"], row["alert_id"], row["timestamp"],
                    row["severity"], row["category"], row["message"], row["decision_id"],
                    row["trade_id"], row["snapshot_id"], row["source"], row["policy_status"],
                    row["metadata_json"], row["delivery_results_json"],
                ),
            )

    def _init_db(self) -> None:
        with sqlite3.connect(self.db_path) as con:
            con.execute("PRAGMA journal_mode=WAL")
            con.execute("PRAGMA synchronous=NORMAL")
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS alert_audit (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    logged_at TEXT NOT NULL,
                    schema_version TEXT NOT NULL,
                    alert_id TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    category TEXT NOT NULL,
                    message TEXT NOT NULL,
                    decision_id TEXT NOT NULL,
                    trade_id TEXT NOT NULL,
                    snapshot_id TEXT NOT NULL,
                    source TEXT NOT NULL,
                    policy_status TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    delivery_results_json TEXT NOT NULL
                )
                """
            )
            con.execute("CREATE INDEX IF NOT EXISTS idx_alert_audit_time ON alert_audit(timestamp)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_alert_audit_severity ON alert_audit(severity, category)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_alert_audit_decision ON alert_audit(decision_id)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_alert_audit_trade ON alert_audit(trade_id)")

    def _path_from_url(self, url: str) -> Path:
        if url.startswith("sqlite:///"):
            return Path(url.replace("sqlite:///", "", 1))
        if url.startswith("sqlite://"):
            return Path(url.replace("sqlite://", "", 1))
        return Path(url)
