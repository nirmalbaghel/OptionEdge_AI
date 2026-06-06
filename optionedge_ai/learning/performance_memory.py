from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from statistics import mean
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple


@dataclass(frozen=True)
class StrategyMemoryKey:
    instrument: str
    strategy: str
    regime: str = "UNKNOWN"
    time_segment: str = "UNKNOWN"


@dataclass
class StrategyMemoryStats:
    key: StrategyMemoryKey
    trades: int = 0
    wins: int = 0
    losses: int = 0
    net_pnl: float = 0.0
    avg_rr: float = 0.0
    avg_chart_score: float = 0.0
    avg_entry_score: float = 0.0
    max_drawdown_proxy: float = 0.0
    last_updated: str = field(default_factory=lambda: datetime.now().isoformat())

    @property
    def win_rate(self) -> float:
        return self.wins / self.trades if self.trades else 0.0

    @property
    def expectancy(self) -> float:
        return self.net_pnl / self.trades if self.trades else 0.0

    def as_dict(self) -> Dict[str, Any]:
        return {
            "instrument": self.key.instrument,
            "strategy": self.key.strategy,
            "regime": self.key.regime,
            "time_segment": self.key.time_segment,
            "trades": self.trades,
            "wins": self.wins,
            "losses": self.losses,
            "win_rate": round(self.win_rate, 4),
            "net_pnl": round(self.net_pnl, 2),
            "expectancy": round(self.expectancy, 2),
            "avg_rr": round(self.avg_rr, 4),
            "avg_chart_score": round(self.avg_chart_score, 2),
            "avg_entry_score": round(self.avg_entry_score, 2),
            "max_drawdown_proxy": round(self.max_drawdown_proxy, 2),
            "last_updated": self.last_updated,
        }


class PerformanceMemory:
    """Self-learning memory built from logged paper/live trades.

    This is intentionally deterministic and transparent. It does not train an ML
    model or alter live decisions by itself; it produces regime/strategy statistics
    that can later feed a confidence-weighting layer after enough shadow/paper data.
    """

    def __init__(self, learning_csv_path: str = "data/logs/learning") -> None:
        self.learning_csv_path = Path(learning_csv_path)

    def load_records(self, paths: Optional[Iterable[str | Path]] = None) -> List[Dict[str, Any]]:
        files = [Path(p) for p in paths] if paths else sorted(self.learning_csv_path.glob("*.csv"))
        records: List[Dict[str, Any]] = []
        for path in files:
            if not path.exists() or path.suffix.lower() != ".csv":
                continue
            with path.open("r", encoding="utf-8", newline="") as f:
                for row in csv.DictReader(f):
                    records.append(dict(row))
        return records

    def aggregate(self, records: Iterable[Mapping[str, Any]]) -> Dict[Tuple[str, str, str, str], StrategyMemoryStats]:
        buckets: Dict[Tuple[str, str, str, str], List[Mapping[str, Any]]] = {}
        for r in records:
            key = (
                str(r.get("instrument") or "UNKNOWN"),
                str(r.get("strategy") or r.get("selected_strategy") or "UNKNOWN"),
                str(r.get("regime") or r.get("market_regime") or "UNKNOWN"),
                str(r.get("time_segment") or "UNKNOWN"),
            )
            buckets.setdefault(key, []).append(r)
        result: Dict[Tuple[str, str, str, str], StrategyMemoryStats] = {}
        for key, rows in buckets.items():
            pnl_values = [self._float(r.get("net_pnl") or r.get("pnl") or 0.0) for r in rows]
            rr_values = [self._float(r.get("rr_ratio") or r.get("risk_reward_ratio") or 0.0) for r in rows]
            chart_values = [self._float(r.get("chart_score") or 0.0) for r in rows]
            entry_values = [self._float(r.get("entry_score") or r.get("final_score") or 0.0) for r in rows]
            stats = StrategyMemoryStats(
                key=StrategyMemoryKey(*key),
                trades=len(rows),
                wins=sum(1 for v in pnl_values if v > 0),
                losses=sum(1 for v in pnl_values if v < 0),
                net_pnl=sum(pnl_values),
                avg_rr=mean(rr_values) if rr_values else 0.0,
                avg_chart_score=mean(chart_values) if chart_values else 0.0,
                avg_entry_score=mean(entry_values) if entry_values else 0.0,
                max_drawdown_proxy=self._drawdown_proxy(pnl_values),
            )
            result[key] = stats
        return result

    def save_summary(self, stats: Mapping[Any, StrategyMemoryStats], path: str | Path = "data/reports/performance_memory.json") -> Path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "generated_at": datetime.now().isoformat(),
            "records": [s.as_dict() for s in stats.values()],
        }
        p.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return p

    def score_strategy(self, stats: StrategyMemoryStats, min_trades: int = 20) -> float:
        if stats.trades < min_trades:
            return 50.0
        expectancy_component = max(-20.0, min(20.0, stats.expectancy / 100.0))
        win_component = (stats.win_rate - 0.5) * 40.0
        drawdown_penalty = min(20.0, abs(stats.max_drawdown_proxy) / 500.0)
        return max(0.0, min(100.0, 50.0 + expectancy_component + win_component - drawdown_penalty))

    def _float(self, value: Any) -> float:
        try:
            return float(value or 0.0)
        except Exception:
            return 0.0

    def _drawdown_proxy(self, pnl_values: List[float]) -> float:
        equity = 0.0
        peak = 0.0
        max_dd = 0.0
        for pnl in pnl_values:
            equity += pnl
            peak = max(peak, equity)
            max_dd = min(max_dd, equity - peak)
        return max_dd
