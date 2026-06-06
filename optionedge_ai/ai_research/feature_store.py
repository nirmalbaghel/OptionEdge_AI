from __future__ import annotations

import csv
import json
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from .models import AIFeatureVector


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        if value in (None, "", "None", "null"):
            return default
        return float(value)
    except Exception:
        return default


def _safe_str(value: Any, default: str = "") -> str:
    if value in (None, "", "None", "null"):
        return default
    return str(value)


class AIFeatureStore:
    """Append-only feature store for AI shadow decisions.

    This class never creates synthetic market features. It only serializes values
    already produced by the live decision pipeline and stores them for future
    walk-forward/offline model training.
    """

    def __init__(self, base_path: str | Path = "data/logs/ai_research") -> None:
        self.base_path = Path(base_path)
        self.base_path.mkdir(parents=True, exist_ok=True)
        self.feature_file = self.base_path / "ai_feature_store.csv"
        self.prediction_file = self.base_path / "ai_shadow_predictions.jsonl"

    def build_from_pipeline(
        self,
        *,
        instrument: str,
        mode: str,
        market: Any,
        chain: Any,
        volatility_report: Any,
        regime: Any,
        chart: Any,
        prediction: Dict[str, Any],
        strategy: str = "",
        candidate: Any = None,
        rr: Any = None,
        smart_execution: Dict[str, Any] | None = None,
        strategy_score: float = 0.0,
    ) -> AIFeatureVector:
        vol_dict = volatility_report.to_dict() if hasattr(volatility_report, "to_dict") else (volatility_report or {})
        chart_meta = getattr(chart, "metadata", {}) or {}
        preflight = chart_meta.get("trade_decision_preflight") or {}
        scenario = getattr(rr, "scenario_report", {}) or {}
        candidate_score = _safe_float(getattr(candidate, "score", strategy_score), strategy_score)
        regime_name = getattr(getattr(regime, "primary_regime", None), "value", None) or _safe_str(getattr(regime, "primary_regime", "UNKNOWN"), "UNKNOWN")
        setup_key = "|".join(x for x in [instrument, strategy or _safe_str(getattr(getattr(candidate, "profile", None), "name", "")), regime_name, _safe_str(getattr(chart, "final_direction", "UNKNOWN"))] if x)
        return AIFeatureVector(
            timestamp=datetime.now().isoformat(timespec="seconds"),
            instrument=instrument,
            mode=str(mode).upper(),
            strategy=strategy or _safe_str(getattr(getattr(candidate, "profile", None), "name", "")),
            setup_key=setup_key,
            regime=regime_name,
            chart_direction=_safe_str(getattr(chart, "final_direction", "UNKNOWN"), "UNKNOWN"),
            chart_score=_safe_float(getattr(chart, "chart_score", 0.0)),
            regime_confidence=_safe_float(getattr(regime, "confidence", 0.0)),
            trend_strength=_safe_float(getattr(regime, "trend_strength", 0.0), _safe_float(preflight.get("trend_strength"), 0.0)),
            liquidity_score=_safe_float(getattr(chain, "liquidity_score", 0.0)),
            spread_score=_safe_float(getattr(chain, "spread_score", 0.0)),
            oi_score=_safe_float(getattr(chain, "oi_score", 0.0)),
            iv_rank=_safe_float(vol_dict.get("iv_rank")),
            iv_percentile=_safe_float(vol_dict.get("iv_percentile")),
            expected_move_pct=_safe_float(vol_dict.get("expected_move_pct")),
            realized_vol=_safe_float(vol_dict.get("realized_vol")),
            implied_vol=_safe_float(vol_dict.get("atm_iv"), _safe_float(vol_dict.get("implied_vol"))),
            premium_decay_risk_score=_safe_float(prediction.get("premium_decay_risk_score"), 100.0 if str(prediction.get("premium_decay_risk", "")).upper() in {"HIGH", "EXTREME"} else 35.0),
            data_truth_score=_safe_float((getattr(chain, "metadata", {}) or {}).get("data_truth_score"), 100.0),
            volatility_score=_safe_float(vol_dict.get("volatility_score"), 50.0),
            trade_quality_score=_safe_float(preflight.get("trade_quality_score"), 0.0),
            rr_ratio=_safe_float(getattr(rr, "rr_ratio", 0.0)),
            probability_of_profit=_safe_float(getattr(rr, "probability_of_profit", 0.0)),
            expected_value=_safe_float(getattr(rr, "net_expected_value", 0.0), _safe_float(scenario.get("expected_value"), 0.0)),
            tail_risk_score=_safe_float(scenario.get("tail_risk_score"), 0.0),
            smart_execution_score=_safe_float((smart_execution or {}).get("execution_quality_score"), 0.0),
            expected_slippage_pct=_safe_float((smart_execution or {}).get("expected_slippage_pct"), _safe_float(scenario.get("slippage_pct"), 0.0)),
            mtf_alignment_score=_safe_float(preflight.get("mtf_score"), _safe_float(preflight.get("mtf_alignment_score"), 0.0)),
            orderflow_score=_safe_float(preflight.get("orderflow_score"), 0.0),
            market_prediction_score=_safe_float(prediction.get("prediction_score"), _safe_float(prediction.get("confidence"), 0.0)),
            candidate_score=candidate_score,
            metadata={
                "prediction": prediction,
                "volatility": vol_dict,
                "preflight": preflight,
                "scenario": scenario,
            },
        )

    def append_features(self, feature: AIFeatureVector) -> None:
        row = feature.to_dict()
        row["metadata"] = json.dumps(row.get("metadata", {}), ensure_ascii=False, default=str)
        write_header = not self.feature_file.exists()
        with self.feature_file.open("a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(row.keys()))
            if write_header:
                writer.writeheader()
            writer.writerow(row)

    def append_prediction(self, prediction: Dict[str, Any]) -> None:
        with self.prediction_file.open("a", encoding="utf-8") as f:
            f.write(json.dumps(prediction, ensure_ascii=False, default=str) + "\n")

    def recent_features(self, instrument: str | None = None, limit: int = 500) -> List[Dict[str, Any]]:
        if not self.feature_file.exists():
            return []
        rows: List[Dict[str, Any]] = []
        try:
            with self.feature_file.open("r", newline="", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    if instrument and str(row.get("instrument", "")).upper() != instrument.upper():
                        continue
                    rows.append(dict(row))
        except Exception:
            return []
        return rows[-limit:]
