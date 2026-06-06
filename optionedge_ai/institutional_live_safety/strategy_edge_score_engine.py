from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, Iterable, List, Tuple

from .models import EdgeScore, first, instrument_of, pnl_of, safe_float, strategy_of


class StrategyEdgeScoreEngine:
    """Measures whether each strategy has enough evidence to remain enabled.

    v11.28.23 adds explicit regime-wise analytics so the dashboard can show not
    only whether a strategy works, but *where it works and where it fails*.
    """

    def __init__(self, config: Dict[str, Any] | None = None):
        cfg = config or {}
        self.min_trades = int(cfg.get("min_trades_for_enable", 10))
        self.min_win_rate = float(cfg.get("min_win_rate_pct", 52.0))
        self.min_profit_factor = float(cfg.get("min_profit_factor", 1.15))
        self.max_drawdown_allowed = float(cfg.get("max_drawdown_allowed", -2500.0))
        self.small_capital_max_loss = float(cfg.get("small_capital_max_avg_loss", 900.0))
        self.min_regime_trades = int(cfg.get("min_regime_trades", 3))

    def evaluate(self, trades: Iterable[Dict[str, Any]], candidates: Iterable[Dict[str, Any]] = (), symbol: str = "ALL") -> List[Dict[str, Any]]:
        grouped: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
        for row in trades:
            inst = instrument_of(row) or str(symbol or "ALL").upper()
            if symbol and symbol.upper() != "ALL" and inst and inst != symbol.upper():
                continue
            grouped[(inst or "UNKNOWN", strategy_of(row))].append(row)

        scores = []
        for (inst, strategy), rows in grouped.items():
            rec = self._score_group(inst, strategy, rows).to_dict()
            rec["regime_win_matrix"] = self.regime_matrix_for_rows(rows)
            rec["regime_enablement"] = self._regime_enablement(rec["regime_win_matrix"])
            scores.append(rec)
        if not scores:
            for row in list(candidates)[-30:]:
                inst = instrument_of(row) or str(symbol or "ALL").upper()
                if symbol and symbol.upper() != "ALL" and inst and inst != symbol.upper():
                    continue
                score = safe_float(first(row.get("trade_quality_score"), row.get("score"), row.get("final_trade_score"), default=0.0))
                scores.append({
                    "symbol": inst or "UNKNOWN", "strategy": strategy_of(row), "trades": 0, "wins": 0, "losses": 0,
                    "win_rate_pct": 0.0, "avg_profit": 0.0, "avg_loss": 0.0, "net_pnl": 0.0, "max_drawdown": 0.0,
                    "profit_factor": 0.0, "edge_score": round(min(45.0, score * 0.45), 2), "recommendation": "PAPER_VALIDATE_MORE",
                    "small_capital_suitability": "UNKNOWN_UNTIL_REAL_TRADES", "best_time_window": "Need closed trade history",
                    "worst_time_window": "Need closed trade history", "regime_notes": first(row.get("primary_reject_reason"), row.get("human_explanation"), default="Candidate exists but closed-trade evidence is not available yet."),
                    "regime_win_matrix": [], "regime_enablement": "Need regime-tagged closed trades.",
                })
        return sorted(scores, key=lambda r: float(r.get("edge_score", 0.0)), reverse=True)

    def regime_matrix(self, trades: Iterable[Dict[str, Any]], symbol: str = "ALL") -> List[Dict[str, Any]]:
        grouped: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = defaultdict(list)
        for row in trades:
            inst = instrument_of(row) or "UNKNOWN"
            if symbol and symbol.upper() != "ALL" and inst and inst != symbol.upper():
                continue
            grouped[(inst, strategy_of(row), self._regime(row))].append(row)
        return [self._regime_score(inst, strategy, regime, rows) for (inst, strategy, regime), rows in grouped.items()]

    def regime_matrix_for_rows(self, rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        inst = instrument_of(rows[0]) if rows else "UNKNOWN"
        strategy = strategy_of(rows[0]) if rows else "UNKNOWN"
        for row in rows:
            grouped[self._regime(row)].append(row)
        return [self._regime_score(inst, strategy, regime, rs) for regime, rs in grouped.items()]

    def _score_group(self, symbol: str, strategy: str, rows: List[Dict[str, Any]]) -> EdgeScore:
        pnls = [pnl_of(r) for r in rows]
        wins = [p for p in pnls if p > 0]
        losses = [p for p in pnls if p < 0]
        gross_win = sum(wins); gross_loss = abs(sum(losses))
        pf = round(gross_win / gross_loss, 3) if gross_loss else (999.0 if gross_win else 0.0)
        win_rate = round(len(wins) / len(pnls) * 100.0, 2) if pnls else 0.0
        drawdown = self._max_drawdown(pnls)
        avg_profit = round(gross_win / len(wins), 2) if wins else 0.0
        avg_loss = round(gross_loss / len(losses), 2) if losses else 0.0
        sample_score = min(20.0, len(rows) / max(1, self.min_trades) * 20.0)
        win_score = min(25.0, max(0.0, (win_rate - 35.0) / 30.0 * 25.0))
        pf_score = min(25.0, max(0.0, pf / 2.0 * 25.0)) if pf < 999 else 25.0
        dd_score = 20.0 if drawdown >= self.max_drawdown_allowed else max(0.0, 20.0 + (drawdown - self.max_drawdown_allowed) / abs(self.max_drawdown_allowed) * 20.0)
        rr_score = 10.0 if avg_loss == 0 else min(10.0, (avg_profit / avg_loss) * 5.0)
        edge_score = round(sample_score + win_score + pf_score + dd_score + rr_score, 2)
        recommendation = "ENABLE" if (len(rows) >= self.min_trades and win_rate >= self.min_win_rate and pf >= self.min_profit_factor and drawdown >= self.max_drawdown_allowed) else "PAPER_ONLY_OR_REVIEW"
        if len(rows) < self.min_trades:
            recommendation = "COLLECT_MORE_PAPER_EVIDENCE"
        if pf < 1.0 or drawdown < self.max_drawdown_allowed:
            recommendation = "DISABLE_UNTIL_REVIEWED"
        small_capital = "GOOD" if avg_loss <= self.small_capital_max_loss and drawdown >= self.max_drawdown_allowed else "RISKY"
        return EdgeScore(strategy, symbol, len(rows), len(wins), len(losses), win_rate, avg_profit, round(avg_loss, 2), round(sum(pnls), 2), round(drawdown, 2), pf, edge_score, recommendation, small_capital, self._time_window(rows, True), self._time_window(rows, False), self._regime_notes(rows))

    def _regime_score(self, symbol: str, strategy: str, regime: str, rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        pnls = [pnl_of(r) for r in rows]
        wins = [p for p in pnls if p > 0]; losses = [p for p in pnls if p < 0]
        gross_loss = abs(sum(losses)); gross_win = sum(wins)
        win_rate = round(len(wins) / len(rows) * 100.0, 2) if rows else 0.0
        pf = round(gross_win / gross_loss, 3) if gross_loss else (999.0 if gross_win else 0.0)
        verdict = "ENABLE_IN_REGIME" if len(rows) >= self.min_regime_trades and win_rate >= self.min_win_rate and pf >= self.min_profit_factor else "AVOID_OR_PAPER_VALIDATE"
        return {"symbol": symbol, "strategy": strategy, "regime": regime, "trades": len(rows), "wins": len(wins), "losses": len(losses), "win_rate_pct": win_rate, "net_pnl": round(sum(pnls), 2), "profit_factor": pf, "verdict": verdict}

    def _regime_enablement(self, matrix: List[Dict[str, Any]]) -> str:
        good = [m.get("regime") for m in matrix if m.get("verdict") == "ENABLE_IN_REGIME"]
        bad = [m.get("regime") for m in matrix if m.get("verdict") != "ENABLE_IN_REGIME"]
        if good and bad:
            return f"Enable only in {', '.join(good)}; avoid/paper-validate in {', '.join(bad)}."
        if good:
            return f"Regime evidence supports: {', '.join(good)}."
        return "No regime has enough positive evidence yet."

    def _max_drawdown(self, pnls: List[float]) -> float:
        equity = 0.0; peak = 0.0; max_dd = 0.0
        for p in pnls:
            equity += p; peak = max(peak, equity); max_dd = min(max_dd, equity - peak)
        return max_dd

    def _time_window(self, rows: List[Dict[str, Any]], best: bool) -> str:
        bucket: Dict[str, float] = defaultdict(float)
        for row in rows:
            t = str(first(row.get("exit_time"), row.get("entry_time"), row.get("timestamp"), default=""))
            try:
                hour = int(t[11:13]) if len(t) >= 13 else int(t[:2])
                label = f"{hour:02d}:00-{hour+1:02d}:00"
            except Exception:
                label = "Unknown"
            bucket[label] += pnl_of(row)
        if not bucket:
            return "Unknown"
        item = max(bucket.items(), key=lambda x: x[1]) if best else min(bucket.items(), key=lambda x: x[1])
        return f"{item[0]} (P&L {round(item[1], 2)})"

    def _regime(self, row: Dict[str, Any]) -> str:
        return str(first(row.get("regime"), row.get("primary_regime"), row.get("trend_day_type"), row.get("market_regime"), row.get("day_type"), default="UNKNOWN")).upper()

    def _regime_notes(self, rows: List[Dict[str, Any]]) -> str:
        matrix = self.regime_matrix_for_rows(rows)
        if not matrix:
            return "No regime-tagged evidence."
        best = max(matrix, key=lambda m: (m.get("net_pnl", 0), m.get("win_rate_pct", 0)))
        worst = min(matrix, key=lambda m: (m.get("net_pnl", 0), m.get("win_rate_pct", 0)))
        return f"Best regime: {best.get('regime')} ({best.get('win_rate_pct')}% win); weakest regime: {worst.get('regime')} ({worst.get('win_rate_pct')}% win)."
