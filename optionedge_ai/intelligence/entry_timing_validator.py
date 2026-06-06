from __future__ import annotations

from typing import Any, Dict, List

from .models import IntelligenceCheck
from .utils import candle_field, clamp, last_candles, safe_float


class EntryTimingValidator:
    """Lower timeframe entry gate. It may return WAIT even when direction is correct."""

    def evaluate(self, strategy_name: str, chart: Any, mtf_candles: Dict[str, List[Any]] | None, mtf_check: IntelligenceCheck, rr: Any = None, entry_signal: Any = None) -> IntelligenceCheck:
        reasons = []
        warnings = []
        hard = False
        score = 70.0
        chart_approved = bool(getattr(chart, "approved", False))
        chart_score = safe_float(getattr(chart, "chart_score", 0), 0)
        if not chart_approved and self._is_directional(strategy_name):
            score -= 22; warnings.append("Chart engine has not approved directional entry")
        if chart_score >= 70:
            score += 10
        elif chart_score < 45 and self._is_directional(strategy_name):
            hard = True; score = min(score, 40); reasons.append("Chart score too weak for directional entry")
        for tf in ("3m", "1m"):
            rows = last_candles((mtf_candles or {}).get(tf, []), 8)
            if rows and self._is_extended(rows):
                warnings.append(f"{tf} candle appears extended; wait for pullback/retest")
                score -= 8
        if mtf_check.action == "WAIT":
            warnings.append("MTF engine recommends waiting for lower timeframe confirmation")
            score -= 12
        if rr is not None and not getattr(rr, "approved", False):
            hard = True; score = min(score, 30); reasons.append("Risk/reward is not approved")
        if entry_signal is not None and not getattr(entry_signal, "approved", False):
            hard = True; score = min(score, 30); reasons.append(getattr(entry_signal, "reason", "Entry signal not approved"))
        score = clamp(score)
        return IntelligenceCheck(
            name="entry_timing_validator",
            approved=not hard,
            action="REJECT" if hard else ("WAIT" if warnings and score < 82 else "ALLOW"),
            score=round(score, 2),
            severity="BLOCK" if hard else ("WARN" if warnings else "INFO"),
            reasons=reasons or ["Entry timing accepted"],
            warnings=warnings,
            metrics={"strategy": strategy_name, "chart_approved": chart_approved, "chart_score": chart_score, "entry_timing_score": round(score, 2)},
        )

    def _is_directional(self, strategy_name: str) -> bool:
        s = (strategy_name or "").lower()
        return any(x in s for x in ("bull", "bear", "momentum", "breakout", "debit", "oi_shift"))

    def _is_extended(self, rows: List[Any]) -> bool:
        ranges = [abs(candle_field(c, "high") - candle_field(c, "low")) for c in rows if candle_field(c, "high") and candle_field(c, "low")]
        if len(ranges) < 4:
            return False
        avg = sum(ranges[:-1]) / max(1, len(ranges) - 1)
        return bool(avg and ranges[-1] > avg * 1.85)
