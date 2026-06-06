from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from statistics import mean, median
from typing import Any, Dict, List

from .data_loader import DashboardDataset


def _float(value: Any, default: float = 0.0) -> float:
    try:
        if value in (None, "", "None"):
            return default
        return float(value)
    except Exception:
        return default


def _is_closed_trade(row: Dict[str, Any]) -> bool:
    status = str(row.get("status", "")).upper()
    return status in {"EXITED", "CLOSED", "COMPLETED", "SQUAREDOFF", "SQUARE_OFF", "FILLED"} or row.get("net_pnl") not in (None, "")


def _pnl(row: Dict[str, Any]) -> float:
    if row.get("net_pnl") not in (None, ""):
        return _float(row.get("net_pnl"))
    return _float(row.get("gross_pnl")) - _float(row.get("charges_total")) - _float(row.get("slippage"))


@dataclass
class ValidationMetrics:
    """Calculated validation metrics used by CLI, JSON and HTML reports."""
    generated_at: str
    source: str
    period: Dict[str, Any]
    summary: Dict[str, Any]
    risk: Dict[str, Any]
    by_strategy: List[Dict[str, Any]]
    by_regime: List[Dict[str, Any]]
    by_time_segment: List[Dict[str, Any]]
    by_chart_direction: List[Dict[str, Any]]
    score_buckets: List[Dict[str, Any]]
    rr_buckets: List[Dict[str, Any]]
    alerts: Dict[str, Any]
    validation_warnings: List[str] = field(default_factory=list)
    recommendations: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "generated_at": self.generated_at,
            "source": self.source,
            "period": self.period,
            "summary": self.summary,
            "risk": self.risk,
            "by_strategy": self.by_strategy,
            "by_regime": self.by_regime,
            "by_time_segment": self.by_time_segment,
            "by_chart_direction": self.by_chart_direction,
            "score_buckets": self.score_buckets,
            "rr_buckets": self.rr_buckets,
            "alerts": self.alerts,
            "validation_warnings": self.validation_warnings,
            "recommendations": self.recommendations,
        }


class ValidationMetricsCalculator:
    """Institutional-style paper/shadow validation metrics calculator."""

    def calculate(self, dataset: DashboardDataset, start: str | None = None, end: str | None = None) -> ValidationMetrics:
        trades = dataset.trades
        closed = [t for t in trades if _is_closed_trade(t)]
        pnls = [_pnl(t) for t in closed]
        wins = [p for p in pnls if p > 0]
        losses = [p for p in pnls if p < 0]
        breakeven = [p for p in pnls if p == 0]
        equity = self._equity_curve(pnls)
        max_dd = self._max_drawdown(equity)
        summary = {
            "total_trade_records": len(trades),
            "closed_trades": len(closed),
            "open_or_pending_trades": max(0, len(trades) - len(closed)),
            "wins": len(wins),
            "losses": len(losses),
            "breakeven": len(breakeven),
            "win_rate_pct": self._pct(len(wins), len(closed)),
            "gross_profit": round(sum(wins), 2),
            "gross_loss": round(abs(sum(losses)), 2),
            "net_pnl": round(sum(pnls), 2),
            "avg_pnl": round(mean(pnls), 2) if pnls else 0.0,
            "median_pnl": round(median(pnls), 2) if pnls else 0.0,
            "profit_factor": round(sum(wins) / abs(sum(losses)), 3) if losses else (999.0 if wins else 0.0),
            "expectancy_per_trade": round(sum(pnls) / len(closed), 2) if closed else 0.0,
            "avg_rr": round(mean([_float(t.get("rr_ratio")) for t in trades if t.get("rr_ratio") not in (None, "")]), 3) if trades else 0.0,
            "avg_final_score": round(mean([_float(t.get("final_score")) for t in trades if t.get("final_score") not in (None, "")]), 2) if trades else 0.0,
        }
        risk = {
            "max_drawdown": round(max_dd, 2),
            "max_win": round(max(wins), 2) if wins else 0.0,
            "max_loss": round(min(losses), 2) if losses else 0.0,
            "avg_win": round(mean(wins), 2) if wins else 0.0,
            "avg_loss": round(mean(losses), 2) if losses else 0.0,
            "loss_streak_max": self._max_streak(pnls, losing=True),
            "win_streak_max": self._max_streak(pnls, losing=False),
            "risk_approved_rate_pct": self._pct(sum(1 for t in trades if str(t.get("risk_approved", "1")) in {"1", "True", "true"}), len(trades)),
            "avg_net_delta": round(mean([_float(t.get("net_delta")) for t in trades]), 3) if trades else 0.0,
            "avg_net_gamma": round(mean([_float(t.get("net_gamma")) for t in trades]), 3) if trades else 0.0,
            "avg_net_theta": round(mean([_float(t.get("net_theta")) for t in trades]), 3) if trades else 0.0,
            "avg_net_vega": round(mean([_float(t.get("net_vega")) for t in trades]), 3) if trades else 0.0,
        }
        metrics = ValidationMetrics(
            generated_at=datetime.now().isoformat(),
            source=dataset.source,
            period={"start": start, "end": end},
            summary=summary,
            risk=risk,
            by_strategy=self._group(trades, "strategy"),
            by_regime=self._group(trades, "regime"),
            by_time_segment=self._group(trades, "time_segment"),
            by_chart_direction=self._group(trades, "chart_direction"),
            score_buckets=self._bucket(trades, "final_score", [0, 50, 60, 70, 80, 90, 101]),
            rr_buckets=self._bucket(trades, "rr_ratio", [0, 1.2, 1.5, 2.0, 3.0, 999]),
            alerts=self._alert_summary(dataset.alerts),
            validation_warnings=list(dataset.warnings),
            recommendations=[],
        )
        metrics.recommendations = self._recommend(metrics)
        return metrics

    def _group(self, trades: List[Dict[str, Any]], key: str) -> List[Dict[str, Any]]:
        groups: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for t in trades:
            groups[str(t.get(key) or "UNKNOWN")].append(t)
        rows = []
        for name, items in groups.items():
            closed = [i for i in items if _is_closed_trade(i)]
            pnls = [_pnl(i) for i in closed]
            wins = [p for p in pnls if p > 0]
            losses = [p for p in pnls if p < 0]
            rows.append({
                key: name,
                "trades": len(items),
                "closed": len(closed),
                "win_rate_pct": self._pct(len(wins), len(closed)),
                "net_pnl": round(sum(pnls), 2),
                "profit_factor": round(sum(wins) / abs(sum(losses)), 3) if losses else (999.0 if wins else 0.0),
                "avg_rr": round(mean([_float(i.get("rr_ratio")) for i in items if i.get("rr_ratio") not in (None, "")]), 3) if items else 0.0,
                "avg_score": round(mean([_float(i.get("final_score")) for i in items if i.get("final_score") not in (None, "")]), 2) if items else 0.0,
            })
        return sorted(rows, key=lambda r: (r["net_pnl"], r["trades"]), reverse=True)

    def _bucket(self, trades: List[Dict[str, Any]], field: str, edges: List[float]) -> List[Dict[str, Any]]:
        rows = []
        for lo, hi in zip(edges[:-1], edges[1:]):
            items = [t for t in trades if lo <= _float(t.get(field), -9999) < hi]
            closed = [i for i in items if _is_closed_trade(i)]
            pnls = [_pnl(i) for i in closed]
            wins = [p for p in pnls if p > 0]
            rows.append({
                "bucket": f"{lo:g}-{hi:g}",
                "trades": len(items),
                "closed": len(closed),
                "win_rate_pct": self._pct(len(wins), len(closed)),
                "net_pnl": round(sum(pnls), 2),
                "avg_pnl": round(mean(pnls), 2) if pnls else 0.0,
            })
        return rows

    def _alert_summary(self, alerts: List[Dict[str, Any]]) -> Dict[str, Any]:
        by_severity: Dict[str, int] = defaultdict(int)
        by_category: Dict[str, int] = defaultdict(int)
        for a in alerts:
            by_severity[str(a.get("severity") or a.get("level") or "UNKNOWN").upper()] += 1
            by_category[str(a.get("category") or "UNKNOWN").upper()] += 1
        return {"total_alerts": len(alerts), "by_severity": dict(sorted(by_severity.items())), "by_category": dict(sorted(by_category.items()))}

    def _equity_curve(self, pnls: List[float]) -> List[float]:
        total = 0.0
        curve = []
        for p in pnls:
            total += p
            curve.append(total)
        return curve

    def _max_drawdown(self, equity: List[float]) -> float:
        peak = 0.0
        max_dd = 0.0
        for x in equity:
            peak = max(peak, x)
            max_dd = min(max_dd, x - peak)
        return max_dd

    def _max_streak(self, pnls: List[float], losing: bool) -> int:
        best = cur = 0
        for p in pnls:
            hit = p < 0 if losing else p > 0
            if hit:
                cur += 1
                best = max(best, cur)
            else:
                cur = 0
        return best

    def _pct(self, numerator: int, denominator: int) -> float:
        return round((numerator / denominator * 100.0), 2) if denominator else 0.0

    def _recommend(self, metrics: ValidationMetrics) -> List[str]:
        recs: List[str] = []
        s = metrics.summary
        r = metrics.risk
        if s["closed_trades"] < 20:
            recs.append("Collect at least 20 closed PAPER/SHADOW trades before judging edge quality.")
        if s["profit_factor"] and s["profit_factor"] < 1.2:
            recs.append("Profit factor is weak; review strategy filters, slippage and no-trade rules before scaling.")
        if s["win_rate_pct"] < 45 and s["closed_trades"] >= 10:
            recs.append("Win rate is below 45%; inspect chart/OI confirmation conflicts and entry timing.")
        if r["loss_streak_max"] >= 3:
            recs.append("Loss streak reached 3+; consider cooldown rules or lower risk after consecutive losses.")
        if abs(r["max_drawdown"]) > max(1.0, abs(s["net_pnl"]) * 0.5) and s["closed_trades"] >= 5:
            recs.append("Drawdown is large relative to net PnL; tighten risk/reward or reduce position size.")
        if metrics.alerts.get("by_severity", {}).get("FATAL", 0) or metrics.alerts.get("by_severity", {}).get("ERROR", 0):
            recs.append("Resolve ERROR/FATAL alerts before enabling restricted/live execution.")
        if not recs:
            recs.append("No critical validation issue detected; continue collecting shadow/paper evidence.")
        return recs
