from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, Iterable, List


class ChartEventSQLiteStore:
    """Dedicated SQLite store for chart-intelligence events.

    CSV logs are human-friendly; this table gives the dashboard/backtesting layer
    a stable relational source for chart intelligence updates and alerts.
    """

    def __init__(self, db_url: str = "sqlite:///data/optionedge_ai.db", enabled: bool = True) -> None:
        self.enabled = bool(enabled)
        self.path = self._path_from_url(db_url)
        if self.enabled:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._init_schema()

    def record(self, event: Dict[str, Any]) -> None:
        if not self.enabled or not event:
            return
        payload = dict(event)
        with sqlite3.connect(self.path) as con:
            con.execute(
                """
                INSERT OR REPLACE INTO chart_events(
                    event_id, timestamp, schema_version, decision_id, trade_id, snapshot_id,
                    instrument, event_type, severity, alert, dashboard_popup, telegram_notify,
                    final_direction, previous_direction, chart_score, previous_chart_score,
                    score_change, confidence, mtf_alignment_score, approved, primary_pattern,
                    primary_pattern_group, primary_pattern_timeframe, primary_pattern_direction,
                    primary_pattern_confidence, invalidation_level, target_level, smc_mode,
                    smc_bias, smc_score_adjustment, smc_hard_reject_flag,
                    smc_major_conflict_direction, smc_conflict_score, reason, message,
                    metadata_json
                ) VALUES (
                    :event_id, :timestamp, :schema_version, :decision_id, :trade_id, :snapshot_id,
                    :instrument, :event_type, :severity, :alert, :dashboard_popup, :telegram_notify,
                    :final_direction, :previous_direction, :chart_score, :previous_chart_score,
                    :score_change, :confidence, :mtf_alignment_score, :approved, :primary_pattern,
                    :primary_pattern_group, :primary_pattern_timeframe, :primary_pattern_direction,
                    :primary_pattern_confidence, :invalidation_level, :target_level, :smc_mode,
                    :smc_bias, :smc_score_adjustment, :smc_hard_reject_flag,
                    :smc_major_conflict_direction, :smc_conflict_score, :reason, :message,
                    :metadata_json
                )
                """,
                self._coerce(payload),
            )

    def _init_schema(self) -> None:
        with sqlite3.connect(self.path) as con:
            con.execute("PRAGMA journal_mode=WAL")
            con.execute("PRAGMA synchronous=NORMAL")
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS chart_events (
                    event_id TEXT PRIMARY KEY,
                    timestamp TEXT NOT NULL,
                    schema_version TEXT,
                    decision_id TEXT,
                    trade_id TEXT,
                    snapshot_id TEXT,
                    instrument TEXT,
                    event_type TEXT,
                    severity TEXT,
                    alert INTEGER,
                    dashboard_popup INTEGER,
                    telegram_notify INTEGER,
                    final_direction TEXT,
                    previous_direction TEXT,
                    chart_score REAL,
                    previous_chart_score REAL,
                    score_change REAL,
                    confidence REAL,
                    mtf_alignment_score REAL,
                    approved INTEGER,
                    primary_pattern TEXT,
                    primary_pattern_group TEXT,
                    primary_pattern_timeframe TEXT,
                    primary_pattern_direction TEXT,
                    primary_pattern_confidence REAL,
                    invalidation_level TEXT,
                    target_level TEXT,
                    smc_mode TEXT,
                    smc_bias TEXT,
                    smc_score_adjustment REAL,
                    smc_hard_reject_flag INTEGER,
                    smc_major_conflict_direction TEXT,
                    smc_conflict_score REAL,
                    reason TEXT,
                    message TEXT,
                    metadata_json TEXT
                )
                """
            )
            con.execute("CREATE INDEX IF NOT EXISTS idx_chart_events_time ON chart_events(timestamp)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_chart_events_instrument_time ON chart_events(instrument, timestamp)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_chart_events_alert ON chart_events(alert, dashboard_popup, telegram_notify)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_chart_events_decision ON chart_events(decision_id)")

    def _coerce(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        out = dict(payload)
        for key in ("alert", "dashboard_popup", "telegram_notify", "approved", "smc_hard_reject_flag"):
            out[key] = 1 if bool(out.get(key)) else 0
        for key in ("invalidation_level", "target_level"):
            if out.get(key) is not None:
                out[key] = str(out.get(key))
        if not isinstance(out.get("metadata_json"), str):
            out["metadata_json"] = json.dumps(out.get("metadata_json", {}), default=str, ensure_ascii=False)
        return out

    def _path_from_url(self, url: str) -> Path:
        if url.startswith("sqlite:///"):
            return Path(url.replace("sqlite:///", "", 1))
        if url.startswith("sqlite://"):
            return Path(url.replace("sqlite://", "", 1))
        return Path(url)
