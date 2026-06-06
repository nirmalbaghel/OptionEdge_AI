from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from .schemas import MarketPredictionReport, PredictionOutcomeRecord
from .math_utils import direction, last, safe_float


class PredictionOutcomeTracker:
    """Stores prediction/outcome records for future learning and calibration."""

    def __init__(self, path: str = "data/logs/prediction_outcomes.jsonl") -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def evaluate_next_candle(self, report: MarketPredictionReport, next_candle: Dict[str, Any]) -> PredictionOutcomeRecord:
        actual = direction(next_candle)
        pred = report.next_candle_bias
        actual_low = safe_float(next_candle.get("low"), None)
        actual_high = safe_float(next_candle.get("high"), None)
        range_touched = False
        if actual_low is not None and actual_high is not None and report.expected_range_low is not None and report.expected_range_high is not None:
            range_touched = actual_low <= report.expected_range_high and actual_high >= report.expected_range_low
        correct = pred == actual or (pred == "NEUTRAL" and actual == "NEUTRAL")
        reason = "" if correct else self._failure_reason(report, next_candle)
        rec = PredictionOutcomeRecord(
            prediction_id=report.prediction_id,
            timestamp=report.timestamp,
            instrument=report.instrument,
            predicted_bias=pred,
            actual_bias=actual,
            direction_correct=correct,
            predicted_low=report.expected_range_low,
            predicted_high=report.expected_range_high,
            actual_low=actual_low,
            actual_high=actual_high,
            range_touched=range_touched,
            confidence=report.next_candle_confidence,
            failure_reason=reason,
            learning_tag=self._learning_tag(report, correct),
        )
        self.append(rec)
        return rec

    def append(self, record: PredictionOutcomeRecord) -> None:
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record.to_dict(), ensure_ascii=False, default=str) + "\n")

    def recent(self, limit: int = 200) -> List[Dict[str, Any]]:
        if not self.path.exists():
            return []
        lines = self.path.read_text(encoding="utf-8").splitlines()[-limit:]
        rows = []
        for line in lines:
            try: rows.append(json.loads(line))
            except Exception: pass
        return rows

    def _failure_reason(self, report: MarketPredictionReport, candle: Dict[str, Any]) -> str:
        if report.fakeout_risk == "HIGH": return "Fakeout/trap risk was high and direction failed"
        if report.reversal_risk == "HIGH": return "Reversal risk was high before forecast"
        return "Actual candle moved opposite to probabilistic bias"

    def _learning_tag(self, report: MarketPredictionReport, correct: bool) -> str:
        if correct: return "FORECAST_WORKED"
        if report.market_regime in {"RANGE_BOUND", "CHOPPY_WAIT"}: return "FAILED_IN_CHOPPY_MARKET"
        if report.fakeout_risk == "HIGH": return "FAILED_DUE_TO_FAKEOUT"
        return "FAILED_NEEDS_RECALIBRATION"
