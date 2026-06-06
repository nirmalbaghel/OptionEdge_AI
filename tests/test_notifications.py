from __future__ import annotations

import sqlite3
from pathlib import Path

from optionedge_ai.config.settings import Settings
from optionedge_ai.alerts.alert_manager import AlertManager
from optionedge_ai.notifications.notification_router import NotificationRouter


def test_notification_router_logs_alert_to_csv_and_db(tmp_path: Path):
    db_path = tmp_path / "alerts.db"
    csv_path = tmp_path / "alert_audit"
    settings = Settings({
        "notifications": {
            "enabled": True,
            "global_min_severity": "WARNING",
            "console": {"enabled": False, "min_severity": "WARNING"},
            "telegram": {"enabled": False, "bot_token": "", "chat_id": "", "min_severity": "ERROR"},
            "alert_logger": {
                "enabled": True,
                "channels": ["CSV", "DB"],
                "csv_path": str(csv_path),
                "db_url": f"sqlite:///{db_path}",
            },
            "rate_limits": {"max_per_minute": 20, "suppress_duplicate_seconds": 0},
        },
        "storage": {"db": {"url": f"sqlite:///{db_path}"}},
    })
    alerts = AlertManager(NotificationRouter(settings))
    record = alerts.emit("ERROR", "TEST", "notification audit test", decision_id="DEC1", trade_id="TR1", snapshot_id="SN1")
    assert record.alert_id
    assert list(csv_path.glob("alert_audit_*.csv"))
    with sqlite3.connect(db_path) as con:
        row = con.execute("SELECT severity, category, decision_id, trade_id, snapshot_id FROM alert_audit LIMIT 1").fetchone()
    assert row == ("ERROR", "TEST", "DEC1", "TR1", "SN1")
