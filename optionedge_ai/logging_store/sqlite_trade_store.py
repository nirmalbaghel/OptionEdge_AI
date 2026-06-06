from __future__ import annotations

import json
import sqlite3
from dataclasses import is_dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional
from uuid import uuid4

from optionedge_ai.contracts.models import SCHEMA_VERSION, to_flat_dict


class SqliteTradeAuditStore:
    """Institutional trade audit database for paper/live trades.

    Design goals:
    - every trade has durable SQLite audit rows, independent of CSV logging;
    - every row carries schema_version, decision_id, trade_id, snapshot_id;
    - raw JSON context is preserved for future replay/self-learning;
    - relational tables make later analytics easy without parsing only CSV files.
    """

    def __init__(self, url: str = "sqlite:///data/optionedge_ai.db", enabled: bool = True):
        self.enabled = bool(enabled)
        self.url = url
        self.path = self._path_from_url(url)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.enabled:
            self.init_schema()

    def init_schema(self) -> Path:
        with self._connect() as con:
            con.execute("PRAGMA journal_mode=WAL")
            con.execute("PRAGMA synchronous=NORMAL")
            con.execute("PRAGMA foreign_keys=ON")
            con.executescript(
                """
                CREATE TABLE IF NOT EXISTS trade_audit (
                    trade_id TEXT PRIMARY KEY,
                    decision_id TEXT NOT NULL,
                    snapshot_id TEXT NOT NULL,
                    schema_version TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    trade_date TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    instrument TEXT NOT NULL,
                    strategy TEXT,
                    status TEXT NOT NULL,
                    trade_signature TEXT,
                    exposure_signature TEXT,
                    direction TEXT,
                    strategy_family TEXT,
                    quantity INTEGER DEFAULT 0,
                    entry_price REAL,
                    exit_price REAL,
                    stop_loss REAL,
                    target REAL,
                    rr_ratio REAL,
                    probability_of_profit REAL,
                    expected_value REAL,
                    net_expected_value REAL,
                    max_profit REAL,
                    max_loss REAL,
                    charges_total REAL,
                    slippage_buffer REAL,
                    gross_pnl REAL,
                    net_pnl REAL,
                    slippage REAL,
                    exit_reason TEXT,
                    data_source TEXT,
                    final_score REAL,
                    selected_strategy TEXT,
                    regime TEXT,
                    regime_confidence REAL,
                    time_segment TEXT,
                    chart_direction TEXT,
                    chart_score REAL,
                    chart_confidence REAL,
                    chart_invalidation_level REAL,
                    chart_target_level REAL,
                    risk_approved INTEGER,
                    margin_used REAL,
                    margin_available REAL,
                    net_delta REAL,
                    net_gamma REAL,
                    net_theta REAL,
                    net_vega REAL,
                    reasons_json TEXT,
                    raw_trade_json TEXT NOT NULL,
                    raw_decision_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS trade_legs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    trade_id TEXT NOT NULL,
                    decision_id TEXT NOT NULL,
                    schema_version TEXT NOT NULL,
                    leg_index INTEGER NOT NULL,
                    instrument TEXT,
                    expiry TEXT,
                    strike REAL,
                    option_type TEXT,
                    transaction_type TEXT,
                    quantity INTEGER,
                    price REAL,
                    tradingsymbol TEXT,
                    exchange TEXT,
                    instrument_token INTEGER,
                    delta REAL,
                    gamma REAL,
                    theta REAL,
                    vega REAL,
                    raw_leg_json TEXT NOT NULL,
                    FOREIGN KEY(trade_id) REFERENCES trade_audit(trade_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS trade_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    trade_id TEXT NOT NULL,
                    decision_id TEXT NOT NULL,
                    snapshot_id TEXT NOT NULL,
                    schema_version TEXT NOT NULL,
                    event_time TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    severity TEXT NOT NULL DEFAULT 'INFO',
                    message TEXT,
                    payload_json TEXT,
                    FOREIGN KEY(trade_id) REFERENCES trade_audit(trade_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS trade_decision_context (
                    trade_id TEXT PRIMARY KEY,
                    decision_id TEXT NOT NULL,
                    snapshot_id TEXT NOT NULL,
                    schema_version TEXT NOT NULL,
                    instrument TEXT NOT NULL,
                    selected_strategy TEXT,
                    final_score REAL,
                    status TEXT,
                    candidates_json TEXT,
                    strike_selection_json TEXT,
                    risk_reward_json TEXT,
                    execution_plan_json TEXT,
                    risk_snapshot_json TEXT,
                    chart_snapshot_json TEXT,
                    reasons_json TEXT,
                    raw_json TEXT NOT NULL,
                    FOREIGN KEY(trade_id) REFERENCES trade_audit(trade_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS trade_learning_features (
                    trade_id TEXT PRIMARY KEY,
                    decision_id TEXT NOT NULL,
                    snapshot_id TEXT NOT NULL,
                    schema_version TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    instrument TEXT NOT NULL,
                    strategy TEXT,
                    mode TEXT,
                    status TEXT,
                    regime TEXT,
                    time_segment TEXT,
                    final_score REAL,
                    rr_ratio REAL,
                    probability_of_profit REAL,
                    net_expected_value REAL,
                    chart_direction TEXT,
                    chart_score REAL,
                    chart_confidence REAL,
                    risk_net_delta REAL,
                    risk_net_gamma REAL,
                    risk_net_theta REAL,
                    risk_net_vega REAL,
                    outcome_label TEXT DEFAULT 'PENDING',
                    outcome_pending INTEGER DEFAULT 1,
                    mae REAL,
                    mfe REAL,
                    gross_pnl REAL,
                    net_pnl REAL,
                    exit_reason TEXT,
                    features_json TEXT NOT NULL,
                    FOREIGN KEY(trade_id) REFERENCES trade_audit(trade_id) ON DELETE CASCADE
                );
                """
            )
            con.execute("CREATE INDEX IF NOT EXISTS idx_trade_audit_date ON trade_audit(trade_date, instrument, strategy)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_trade_audit_decision ON trade_audit(decision_id)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_trade_audit_status ON trade_audit(status)")
            for column_def in (
                "trade_signature TEXT", "exposure_signature TEXT", "direction TEXT", "strategy_family TEXT",
                "expiry TEXT", "entry_spread_value REAL", "current_spread_value REAL",
                "sl_spread_value REAL", "target_spread_value REAL", "capital_blocked REAL",
                "capital_released REAL", "requested_quantity INTEGER", "approved_quantity INTEGER",
                "final_trade_quantity INTEGER", "spread_quantity INTEGER", "remaining_quantity INTEGER",
                "protection_status TEXT", "fill_verified TEXT", "sl_verified TEXT", "target_verified TEXT",
                "pnl_reliability TEXT", "booked_pnl REAL", "unrealized_pnl REAL", "lifecycle_state TEXT"
            ):
                column = column_def.split()[0]
                try:
                    con.execute(f"ALTER TABLE trade_audit ADD COLUMN {column_def}")
                except sqlite3.OperationalError:
                    pass
            con.execute("CREATE INDEX IF NOT EXISTS idx_trade_audit_signature ON trade_audit(trade_signature)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_trade_events_trade ON trade_events(trade_id, event_time)")
        return self.path

    def record_trade(self, decision: Any, execution_result: Any) -> Optional[str]:
        """Persist one paper/live trade plus its decision context.

        Returns the trade_id when a trade-like execution result exists, else None.
        """
        if not self.enabled or execution_result is None:
            return None

        trade = self._to_dict(execution_result)
        decision_dict = self._to_dict(decision)
        status = str(trade.get("status", ""))
        # Persist only actual trade records. NO_EXECUTION/BLOCKED rows remain in generic logs.
        if not status or status in {"NO_EXECUTION", "BLOCKED_BY_SUPERVISOR", "BLOCKED"}:
            return None

        now = datetime.now()
        trade_id = str(trade.get("trade_id") or f"TRD-{now.strftime('%Y%m%d-%H%M%S')}-{uuid4().hex[:8]}")
        decision_id = str(trade.get("decision_id") or decision_dict.get("decision_id") or "NO_DECISION")
        snapshot_id = str(trade.get("snapshot_id") or decision_dict.get("market_snapshot_id") or decision_dict.get("option_chain_snapshot_id") or f"SNAP-{uuid4().hex[:8]}")
        schema_version = str(trade.get("schema_version") or decision_dict.get("schema_version") or SCHEMA_VERSION)

        rr = decision_dict.get("risk_reward") or {}
        risk = decision_dict.get("risk_snapshot") or {}
        regime = decision_dict.get("regime") or {}
        chart = decision_dict.get("chart_snapshot") or {}
        reasons = decision_dict.get("reasons") or trade.get("reasons") or []

        row = {
            "trade_id": trade_id,
            "decision_id": decision_id,
            "snapshot_id": snapshot_id,
            "schema_version": schema_version,
            "created_at": str(trade.get("timestamp") or now.isoformat()),
            "updated_at": now.isoformat(),
            "trade_date": now.strftime("%Y-%m-%d"),
            "mode": self._enum_value(trade.get("mode") or (decision_dict.get("execution_plan") or {}).get("mode") or "UNKNOWN"),
            "instrument": str(trade.get("instrument") or decision_dict.get("instrument") or "UNKNOWN"),
            "strategy": str(trade.get("strategy") or decision_dict.get("selected_strategy") or "UNKNOWN"),
            "status": status,
            "trade_signature": trade.get("trade_signature"),
            "exposure_signature": trade.get("exposure_signature"),
            "direction": trade.get("direction"),
            "strategy_family": trade.get("strategy_family"),
            "expiry": trade.get("expiry"),
            "entry_spread_value": self._float(trade.get("entry_spread_value")),
            "current_spread_value": self._float(trade.get("current_spread_value")),
            "sl_spread_value": self._float(trade.get("sl_spread_value")),
            "target_spread_value": self._float(trade.get("target_spread_value")),
            "capital_blocked": self._float(trade.get("capital_blocked")),
            "capital_released": self._float(trade.get("capital_released")),
            "requested_quantity": self._int(trade.get("requested_quantity")),
            "approved_quantity": self._int(trade.get("approved_quantity")),
            "final_trade_quantity": self._int(trade.get("final_trade_quantity")),
            "spread_quantity": self._int(trade.get("spread_quantity")),
            "remaining_quantity": self._int(trade.get("remaining_quantity")),
            "protection_status": trade.get("protection_status"),
            "fill_verified": trade.get("fill_verified"),
            "sl_verified": trade.get("sl_verified"),
            "target_verified": trade.get("target_verified"),
            "pnl_reliability": trade.get("pnl_reliability"),
            "booked_pnl": self._float(trade.get("booked_pnl")),
            "unrealized_pnl": self._float(trade.get("unrealized_pnl")),
            "lifecycle_state": trade.get("lifecycle_state"),
            "quantity": self._int(trade.get("quantity")),
            "entry_price": self._float(trade.get("entry_price")),
            "exit_price": self._float(trade.get("exit_price")),
            "stop_loss": self._float(trade.get("stop_loss")),
            "target": self._float(trade.get("target")),
            "rr_ratio": self._float(trade.get("rr_ratio") or rr.get("rr_ratio")),
            "probability_of_profit": self._float(rr.get("probability_of_profit")),
            "expected_value": self._float(rr.get("expected_value")),
            "net_expected_value": self._float(rr.get("net_expected_value")),
            "max_profit": self._float(rr.get("max_profit")),
            "max_loss": self._float(rr.get("max_loss")),
            "charges_total": self._float((rr.get("charges") or {}).get("total")),
            "slippage_buffer": self._float(rr.get("slippage_buffer")),
            "gross_pnl": self._float(trade.get("gross_pnl")),
            "net_pnl": self._float(trade.get("net_pnl")),
            "slippage": self._float(trade.get("slippage")),
            "exit_reason": trade.get("exit_reason"),
            "data_source": str(decision_dict.get("data_source") or "UNKNOWN"),
            "final_score": self._float(decision_dict.get("final_score")),
            "selected_strategy": decision_dict.get("selected_strategy"),
            "regime": self._enum_value(regime.get("primary_regime")),
            "regime_confidence": self._float(regime.get("confidence")),
            "time_segment": regime.get("time_segment"),
            "chart_direction": chart.get("final_direction"),
            "chart_score": self._float(chart.get("chart_score")),
            "chart_confidence": self._float(chart.get("confidence")),
            "chart_invalidation_level": self._float(chart.get("invalidation_level")),
            "chart_target_level": self._float(chart.get("target_level")),
            "risk_approved": 1 if bool(risk.get("approved", True)) else 0,
            "margin_used": self._float(risk.get("margin_used")),
            "margin_available": self._float(risk.get("margin_available")),
            "net_delta": self._float(risk.get("net_delta")),
            "net_gamma": self._float(risk.get("net_gamma")),
            "net_theta": self._float(risk.get("net_theta")),
            "net_vega": self._float(risk.get("net_vega")),
            "reasons_json": self._json(reasons),
            "raw_trade_json": self._json(trade),
            "raw_decision_json": self._json(decision_dict),
        }

        with self._connect() as con:
            self._upsert_trade(con, row)
            self._replace_legs(con, trade_id, decision_id, schema_version, trade.get("legs") or [])
            self._replace_decision_context(con, trade_id, decision_id, snapshot_id, schema_version, decision_dict)
            self._replace_learning_features(con, trade_id, decision_id, snapshot_id, schema_version, row, trade, decision_dict)
            self._insert_event(
                con,
                trade_id=trade_id,
                decision_id=decision_id,
                snapshot_id=snapshot_id,
                schema_version=schema_version,
                event_type="TRADE_RECORDED",
                severity="INFO",
                message=f"{row['mode']} trade persisted with status={status}",
                payload={"status": status, "strategy": row["strategy"], "instrument": row["instrument"]},
            )
        return trade_id

    def record_event(self, trade_id: str, decision_id: str, snapshot_id: str, event_type: str, message: str, payload: Optional[Dict[str, Any]] = None, severity: str = "INFO") -> None:
        if not self.enabled:
            return
        with self._connect() as con:
            self._insert_event(con, trade_id, decision_id, snapshot_id, SCHEMA_VERSION, event_type, severity, message, payload or {})

    def summarize(self) -> Dict[str, Any]:
        if not self.enabled or not self.path.exists():
            return {"enabled": self.enabled, "path": str(self.path), "exists": False}
        with self._connect() as con:
            total = con.execute("SELECT COUNT(*) FROM trade_audit").fetchone()[0]
            by_status = [dict(r) for r in con.execute("SELECT status, COUNT(*) AS count FROM trade_audit GROUP BY status ORDER BY count DESC")]
            by_strategy = [dict(r) for r in con.execute("SELECT strategy, COUNT(*) AS count FROM trade_audit GROUP BY strategy ORDER BY count DESC LIMIT 10")]
        return {"enabled": True, "path": str(self.path), "exists": True, "total_trades": total, "by_status": by_status, "top_strategies": by_strategy}

    def _upsert_trade(self, con: sqlite3.Connection, row: Dict[str, Any]) -> None:
        keys = list(row.keys())
        placeholders = ",".join("?" for _ in keys)
        updates = ",".join(f"{k}=excluded.{k}" for k in keys if k != "trade_id")
        con.execute(
            f"INSERT INTO trade_audit({','.join(keys)}) VALUES({placeholders}) ON CONFLICT(trade_id) DO UPDATE SET {updates}",
            [row[k] for k in keys],
        )

    def _replace_legs(self, con: sqlite3.Connection, trade_id: str, decision_id: str, schema_version: str, legs: Iterable[Dict[str, Any]]) -> None:
        con.execute("DELETE FROM trade_legs WHERE trade_id=?", (trade_id,))
        for idx, leg in enumerate(legs):
            leg = self._to_dict(leg)
            con.execute(
                """
                INSERT INTO trade_legs(
                    trade_id, decision_id, schema_version, leg_index, instrument, expiry,
                    strike, option_type, transaction_type, quantity, price, tradingsymbol,
                    exchange, instrument_token, delta, gamma, theta, vega, raw_leg_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    trade_id,
                    decision_id,
                    schema_version,
                    idx,
                    leg.get("instrument"),
                    leg.get("expiry"),
                    self._float(leg.get("strike")),
                    self._enum_value(leg.get("option_type")),
                    self._enum_value(leg.get("transaction")),
                    self._int(leg.get("quantity")),
                    self._float(leg.get("price")),
                    leg.get("tradingsymbol"),
                    leg.get("exchange"),
                    self._int(leg.get("instrument_token")),
                    self._float(leg.get("delta")),
                    self._float(leg.get("gamma")),
                    self._float(leg.get("theta")),
                    self._float(leg.get("vega")),
                    self._json(leg),
                ),
            )

    def _replace_decision_context(self, con: sqlite3.Connection, trade_id: str, decision_id: str, snapshot_id: str, schema_version: str, decision: Dict[str, Any]) -> None:
        con.execute("DELETE FROM trade_decision_context WHERE trade_id=?", (trade_id,))
        con.execute(
            """
            INSERT INTO trade_decision_context(
                trade_id, decision_id, snapshot_id, schema_version, instrument,
                selected_strategy, final_score, status, candidates_json,
                strike_selection_json, risk_reward_json, execution_plan_json,
                risk_snapshot_json, chart_snapshot_json, reasons_json, raw_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                trade_id,
                decision_id,
                snapshot_id,
                schema_version,
                decision.get("instrument", "UNKNOWN"),
                decision.get("selected_strategy"),
                self._float(decision.get("final_score")),
                self._enum_value(decision.get("status")),
                self._json(decision.get("candidates") or []),
                self._json(decision.get("strike_selection") or {}),
                self._json(decision.get("risk_reward") or {}),
                self._json(decision.get("execution_plan") or {}),
                self._json(decision.get("risk_snapshot") or {}),
                self._json(decision.get("chart_snapshot") or {}),
                self._json(decision.get("reasons") or []),
                self._json(decision),
            ),
        )

    def _replace_learning_features(self, con: sqlite3.Connection, trade_id: str, decision_id: str, snapshot_id: str, schema_version: str, row: Dict[str, Any], trade: Dict[str, Any], decision: Dict[str, Any]) -> None:
        con.execute("DELETE FROM trade_learning_features WHERE trade_id=?", (trade_id,))
        features = {
            "trade": row,
            "decision_summary": {
                "selected_strategy": decision.get("selected_strategy"),
                "final_score": decision.get("final_score"),
                "reasons": decision.get("reasons"),
                "data_source": decision.get("data_source"),
            },
            "future_labels": {
                "outcome_label": "PENDING",
                "outcome_pending": True,
                "requires_eod_update": True,
            },
        }
        con.execute(
            """
            INSERT INTO trade_learning_features(
                trade_id, decision_id, snapshot_id, schema_version, created_at,
                instrument, strategy, mode, status, regime, time_segment,
                final_score, rr_ratio, probability_of_profit, net_expected_value,
                chart_direction, chart_score, chart_confidence,
                risk_net_delta, risk_net_gamma, risk_net_theta, risk_net_vega,
                mae, mfe, gross_pnl, net_pnl, exit_reason, features_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                trade_id,
                decision_id,
                snapshot_id,
                schema_version,
                datetime.now().isoformat(),
                row.get("instrument"),
                row.get("strategy"),
                row.get("mode"),
                row.get("status"),
                row.get("regime"),
                row.get("time_segment"),
                row.get("final_score"),
                row.get("rr_ratio"),
                row.get("probability_of_profit"),
                row.get("net_expected_value"),
                row.get("chart_direction"),
                row.get("chart_score"),
                row.get("chart_confidence"),
                row.get("net_delta"),
                row.get("net_gamma"),
                row.get("net_theta"),
                row.get("net_vega"),
                self._float(trade.get("mae")),
                self._float(trade.get("mfe")),
                self._float(trade.get("gross_pnl")),
                self._float(trade.get("net_pnl")),
                trade.get("exit_reason"),
                self._json(features),
            ),
        )

    def _insert_event(self, con: sqlite3.Connection, trade_id: str, decision_id: str, snapshot_id: str, schema_version: str, event_type: str, severity: str, message: str, payload: Optional[Dict[str, Any]]) -> None:
        con.execute(
            """
            INSERT INTO trade_events(trade_id, decision_id, snapshot_id, schema_version, event_time, event_type, severity, message, payload_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (trade_id, decision_id, snapshot_id, schema_version, datetime.now().isoformat(), event_type, severity, message, self._json(payload or {})),
        )

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.path)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        return con

    def _path_from_url(self, url: str) -> Path:
        if url.startswith("sqlite:///"):
            return Path(url.replace("sqlite:///", "", 1))
        if url.startswith("sqlite://"):
            return Path(url.replace("sqlite://", "", 1))
        return Path(url)

    def _to_dict(self, obj: Any) -> Dict[str, Any]:
        if obj is None:
            return {}
        if isinstance(obj, dict):
            return obj
        if is_dataclass(obj) or hasattr(obj, "__dataclass_fields__"):
            return to_flat_dict(obj)
        if hasattr(obj, "__dict__"):
            return dict(obj.__dict__)
        return {"value": obj}

    def _enum_value(self, value: Any) -> Optional[str]:
        if value is None:
            return None
        if hasattr(value, "value"):
            return str(value.value)
        return str(value)

    def _float(self, value: Any) -> Optional[float]:
        try:
            if value in (None, ""):
                return None
            return float(value)
        except Exception:
            return None

    def _int(self, value: Any) -> int:
        try:
            if value in (None, ""):
                return 0
            return int(float(value))
        except Exception:
            return 0

    def _json(self, value: Any) -> str:
        return json.dumps(value, default=str, ensure_ascii=False, sort_keys=True)
