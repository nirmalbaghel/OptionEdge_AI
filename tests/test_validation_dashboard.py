from __future__ import annotations

import sqlite3
from pathlib import Path

from optionedge_ai.config.settings import Settings
from optionedge_ai.validation_dashboard import ValidationDashboardRunner


def test_validation_dashboard_generates_html_and_json(tmp_path: Path):
    db = tmp_path / "optionedge_ai.db"
    with sqlite3.connect(db) as con:
        con.executescript('''
        CREATE TABLE trade_audit (
            trade_id TEXT PRIMARY KEY,
            decision_id TEXT,
            snapshot_id TEXT,
            schema_version TEXT,
            created_at TEXT,
            trade_date TEXT,
            mode TEXT,
            instrument TEXT,
            strategy TEXT,
            status TEXT,
            rr_ratio REAL,
            net_pnl REAL,
            final_score REAL,
            regime TEXT,
            time_segment TEXT,
            chart_direction TEXT,
            risk_approved INTEGER,
            net_delta REAL,
            net_gamma REAL,
            net_theta REAL,
            net_vega REAL
        );
        CREATE TABLE alert_audit (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT,
            severity TEXT,
            category TEXT,
            message TEXT
        );
        ''')
        con.execute("INSERT INTO trade_audit VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            "T1", "D1", "S1", "7.0.0", "2026-05-19T10:00:00", "2026-05-19", "PAPER", "BANKNIFTY", "Bull Call Spread", "CLOSED", 2.0, 108.0, 82.0, "TREND_UP", "MORNING", "BULLISH", 1, 10, 0.1, -25, 120,
        ))
        con.execute("INSERT INTO trade_audit VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            "T2", "D2", "S2", "7.0.0", "2026-05-19T11:00:00", "2026-05-19", "PAPER", "BANKNIFTY", "Iron Condor", "CLOSED", 1.5, -82.0, 68.0, "SIDEWAYS", "MIDDAY", "NEUTRAL", 1, 2, 0.2, 35, -80,
        ))
    settings = Settings({
        "storage": {"db": {"url": f"sqlite:///{db}"}, "csv": {"base_path": str(tmp_path / "logs")}},
        "validation_dashboard": {"output_dir": str(tmp_path / "reports")},
    })
    result = ValidationDashboardRunner(settings).run(mode="PAPER")
    assert result.status == "GENERATED"
    assert result.closed_trades == 2
    assert Path(result.html_path).exists()
    assert Path(result.json_path).exists()
