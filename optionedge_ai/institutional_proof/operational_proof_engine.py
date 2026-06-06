from __future__ import annotations

import csv
from dataclasses import dataclass, field, asdict
from datetime import datetime, date
from pathlib import Path
from statistics import mean
from typing import Any, Dict, List


@dataclass(frozen=True)
class OperationalProofReport:
    timestamp: str
    approved_for_restricted_live: bool
    shadow_days: int
    min_shadow_days: int
    paper_broker_pnl_delta: float
    max_allowed_pnl_delta: float
    slippage_avg: float
    slippage_p95: float
    missed_trades: int
    broker_desync_events: int
    stale_quote_blocks: int
    strategy_edge_reports: List[Dict[str, Any]] = field(default_factory=list)
    regime_pnl: Dict[str, float] = field(default_factory=dict)
    same_day_expiry_pnl: float = 0.0
    reasons: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class OperationalProofEngine:
    """Forward-validation evidence layer for institutional readiness.

    Unit tests do not make a trading system desk-grade. This engine summarizes
    15-30 trading days of SHADOW/PAPER evidence: paper-vs-broker quote drift,
    slippage, missed trades, broker desync, stale quote blocks, loss reasons,
    strategy edge and regime-wise P&L.
    """

    def __init__(self, settings: Any = None):
        self.settings = settings
        self.base_path = Path(self._get("storage.csv.base_path", "data/logs"))
        self.min_shadow_days = int(self._get("operational_proof.min_shadow_days", 20))
        self.max_pnl_delta = float(self._get("operational_proof.max_paper_broker_pnl_delta", 250.0))
        self.max_desync_events = int(self._get("operational_proof.max_broker_desync_events", 0))
        self.max_stale_quote_blocks = int(self._get("operational_proof.max_stale_quote_blocks", 3))
        self.max_missed_trades = int(self._get("operational_proof.max_missed_trades", 5))

    def build_report(self) -> OperationalProofReport:
        trades = self._read_any(["trade_audit.csv", "trades.csv", "paper_trades.csv", "live_trades.csv"])
        recon = self._read_any(["reconciliation_events.csv", "broker_reconciliation.csv"])
        dq = self._read_any(["data_quality_events.csv", "institutional_market_data_gate.csv"])
        shadow_days = len({self._day(r.get("timestamp") or r.get("entry_time") or r.get("date")) for r in trades if str(r.get("mode") or "").upper() in {"SHADOW", "PAPER"} and self._day(r.get("timestamp") or r.get("entry_time") or r.get("date"))})
        paper_pnl = sum(self._num(r.get("paper_pnl") or r.get("net_pnl") or r.get("pnl")) for r in trades if str(r.get("mode") or "").upper() == "PAPER")
        broker_pnl = sum(self._num(r.get("broker_pnl") or r.get("live_pnl") or r.get("actual_pnl")) for r in trades if r.get("broker_pnl") or r.get("live_pnl") or r.get("actual_pnl"))
        pnl_delta = abs(paper_pnl - broker_pnl) if broker_pnl else 0.0
        slippages = sorted(abs(self._num(r.get("slippage") or r.get("slippage_cost") or r.get("slippage_pct"))) for r in trades)
        slip_avg = mean(slippages) if slippages else 0.0
        slip_p95 = slippages[int(0.95 * (len(slippages)-1))] if slippages else 0.0
        missed = sum(1 for r in trades if "MISSED" in str(r.get("status") or r.get("reason") or "").upper())
        desync = sum(1 for r in recon if not self._truthy(r.get("approved")) or "DESYNC" in str(r.get("status") or "").upper())
        stale = sum(1 for r in dq if "STALE" in str(r.get("reason") or r.get("reasons") or r.get("status") or "").upper())
        regime: Dict[str, float] = {}
        strat: Dict[str, Dict[str, Any]] = {}
        same_day_pnl = 0.0
        for r in trades:
            pnl = self._num(r.get("net_pnl") or r.get("pnl") or r.get("gross_pnl"))
            rg = str(r.get("regime") or r.get("primary_regime") or "UNKNOWN")
            regime[rg] = regime.get(rg, 0.0) + pnl
            st = str(r.get("strategy") or r.get("selected_strategy") or "UNKNOWN")
            row = strat.setdefault(st, {"strategy": st, "trades": 0, "net_pnl": 0.0, "wins": 0})
            row["trades"] += 1; row["net_pnl"] += pnl; row["wins"] += 1 if pnl > 0 else 0
            if self._truthy(r.get("same_day_expiry") or r.get("expiry_day")):
                same_day_pnl += pnl
        strat_reports = []
        for row in strat.values():
            row["win_rate"] = round(row["wins"] / row["trades"], 4) if row["trades"] else 0.0
            row["net_pnl"] = round(row["net_pnl"], 2)
            strat_reports.append(row)
        reasons = []
        checks = [
            (shadow_days >= self.min_shadow_days, f"SHADOW_DAYS_INSUFFICIENT:{shadow_days}/{self.min_shadow_days}"),
            (pnl_delta <= self.max_pnl_delta, f"PAPER_BROKER_PNL_DELTA_TOO_HIGH:{pnl_delta}>{self.max_pnl_delta}"),
            (desync <= self.max_desync_events, f"BROKER_DESYNC_EVENTS:{desync}>{self.max_desync_events}"),
            (stale <= self.max_stale_quote_blocks, f"STALE_QUOTE_BLOCKS:{stale}>{self.max_stale_quote_blocks}"),
            (missed <= self.max_missed_trades, f"MISSED_TRADES:{missed}>{self.max_missed_trades}"),
        ]
        for ok, msg in checks:
            if not ok:
                reasons.append(msg)
        return OperationalProofReport(datetime.now().isoformat(), not reasons, shadow_days, self.min_shadow_days, round(pnl_delta, 2), self.max_pnl_delta, round(slip_avg, 4), round(slip_p95, 4), missed, desync, stale, strat_reports, {k: round(v, 2) for k,v in regime.items()}, round(same_day_pnl, 2), reasons or ["Operational proof requirements satisfied"])

    def _read_any(self, names: List[str]) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        for n in names:
            p = self.base_path / n
            if p.exists():
                try:
                    with p.open("r", newline="", encoding="utf-8") as f:
                        rows.extend(list(csv.DictReader(f)))
                except Exception:
                    pass
        return rows

    @staticmethod
    def _day(v: Any) -> str:
        if not v: return ""
        try: return str(datetime.fromisoformat(str(v)[:19]).date())
        except Exception: return str(v)[:10]

    @staticmethod
    def _num(v: Any) -> float:
        try: return float(v or 0)
        except Exception: return 0.0

    @staticmethod
    def _truthy(v: Any) -> bool:
        return str(v).strip().lower() in {"1", "true", "yes", "y", "same_day", "expiry"}

    def _get(self, key: str, default: Any = None) -> Any:
        return getattr(self.settings, "get", lambda k, d=None: d)(key, default)
