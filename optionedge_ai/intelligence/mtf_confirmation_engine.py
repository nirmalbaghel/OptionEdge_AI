from __future__ import annotations

from typing import Any, Dict, List

from .models import IntelligenceCheck
from .utils import candle_field, clamp, last_candles, pct_change, safe_float


class MTFConfirmationEngine:
    """Hard multi-timeframe decision gate.

    Contract:
    - 30m/15m decide market direction and major structure
    - 5m confirms the setup
    - 3m/1m validate entry timing only
    """

    STRUCTURE_TFS = ("30m", "15m")
    SETUP_TFS = ("5m",)
    ENTRY_TFS = ("3m", "1m")

    def evaluate(self, mtf_candles: Dict[str, List[Any]] | None, chart: Any, strategy_name: str | None = None) -> IntelligenceCheck:
        mtf_candles = mtf_candles or {}
        tf_metrics: Dict[str, Dict[str, Any]] = {}
        for tf in ["30m", "15m", "5m", "3m", "1m"]:
            tf_metrics[tf] = self._tf_direction(mtf_candles.get(tf) or mtf_candles.get(tf.upper()) or [])
        chart_dir = str(getattr(chart, "final_direction", "NEUTRAL") or "NEUTRAL").upper()
        if chart_dir not in {"BULLISH", "BEARISH"}:
            chart_dir = self._dominant([tf_metrics["15m"]["direction"], tf_metrics["5m"]["direction"]])
        structure_dirs = [tf_metrics[t]["direction"] for t in self.STRUCTURE_TFS if tf_metrics[t]["direction"] != "NEUTRAL"]
        setup_dir = tf_metrics["5m"]["direction"]
        entry_dirs = [tf_metrics[t]["direction"] for t in self.ENTRY_TFS if tf_metrics[t]["direction"] != "NEUTRAL"]
        structure_dir = self._dominant(structure_dirs)

        reasons = []
        warnings = []
        hard = False
        if not any(m["candles"] >= 3 for m in tf_metrics.values()):
            hard = True; reasons.append("MTF candles unavailable; cannot approve blind trade")
        if strategy_name and self._is_directional(strategy_name):
            if structure_dir == "NEUTRAL":
                hard = True; reasons.append("30m/15m structure is neutral; directional strategy blocked")
            elif chart_dir in {"BULLISH", "BEARISH"} and chart_dir != structure_dir:
                hard = True; reasons.append(f"Chart direction {chart_dir} conflicts with 30m/15m structure {structure_dir}")
            elif setup_dir not in {"NEUTRAL", structure_dir}:
                hard = True; reasons.append(f"5m setup {setup_dir} conflicts with higher timeframe {structure_dir}")
            if entry_dirs and any(d != structure_dir for d in entry_dirs):
                warnings.append("1m/3m entry is not aligned yet; prefer WAIT for pullback/confirmation")
        else:
            if structure_dir == "NEUTRAL" and setup_dir == "NEUTRAL":
                warnings.append("MTF direction is neutral; only non-directional defined-risk strategies are acceptable")

        aligned = 0
        total = 0
        expected = structure_dir if structure_dir != "NEUTRAL" else chart_dir
        weights = {"30m": 22, "15m": 28, "5m": 25, "3m": 15, "1m": 10}
        for tf, weight in weights.items():
            d = tf_metrics[tf]["direction"]
            if d == "NEUTRAL" or expected == "NEUTRAL":
                total += weight * 0.4
            else:
                total += weight
                if d == expected:
                    aligned += weight
        score = clamp((aligned / total * 100) if total else 0)
        if hard:
            score = min(score, 40)
        action = "REJECT" if hard else ("WAIT" if warnings and score < 78 else "ALLOW")
        return IntelligenceCheck(
            name="mtf_confirmation_engine",
            approved=not hard,
            action=action,
            score=round(score, 2),
            severity="BLOCK" if hard else ("WARN" if warnings else "INFO"),
            reasons=reasons or [f"30m/15m={structure_dir}, 5m={setup_dir}, entry={entry_dirs or ['NEUTRAL']}, score={round(score,2)}"],
            warnings=warnings,
            metrics={"timeframes": tf_metrics, "structure_direction": structure_dir, "setup_direction": setup_dir, "entry_directions": entry_dirs, "chart_direction": chart_dir, "mtf_alignment_score": round(score, 2)},
        )

    def _tf_direction(self, candles: List[Any]) -> Dict[str, Any]:
        rows = last_candles(candles, 20)
        if len(rows) < 2:
            return {"direction": "NEUTRAL", "change_pct": 0.0, "candles": len(rows), "momentum": 0.0, "extended": False}
        first = candle_field(rows[0], "close") or candle_field(rows[0], "open")
        last = candle_field(rows[-1], "close")
        change = pct_change(first, last)
        bodies = [abs(candle_field(c, "close") - candle_field(c, "open")) for c in rows[-5:]]
        ranges = [abs(candle_field(c, "high") - candle_field(c, "low")) for c in rows[-5:]]
        avg_range = sum(ranges) / len(ranges) if ranges else 0.0
        last_range = ranges[-1] if ranges else 0.0
        last_body = bodies[-1] if bodies else 0.0
        threshold = 0.045 if len(rows) <= 5 else 0.06
        direction = "BULLISH" if change > threshold else ("BEARISH" if change < -threshold else "NEUTRAL")
        if direction == "NEUTRAL" and last_body and avg_range and last_body / avg_range > 0.55:
            direction = "BULLISH" if candle_field(rows[-1], "close") > candle_field(rows[-1], "open") else "BEARISH"
        return {"direction": direction, "change_pct": round(change, 4), "candles": len(rows), "momentum": round(last_body / avg_range, 3) if avg_range else 0.0, "extended": bool(avg_range and last_range > avg_range * 1.75)}

    def _dominant(self, dirs: List[str]) -> str:
        dirs = [d for d in dirs if d in {"BULLISH", "BEARISH"}]
        if not dirs:
            return "NEUTRAL"
        return "BULLISH" if dirs.count("BULLISH") >= dirs.count("BEARISH") else "BEARISH"

    def _is_directional(self, strategy_name: str) -> bool:
        s = strategy_name.lower()
        return any(x in s for x in ("bull", "bear", "momentum", "breakout", "put_spread", "call_spread", "oi_shift"))
