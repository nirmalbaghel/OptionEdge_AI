from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

from .entry_quality_model import EntryQualityModel
from .exit_quality_model import ExitQualityModel
from .feature_store import AIFeatureStore
from .model_drift_monitor import ModelDriftMonitor
from .models import AIFeatureVector, AIPredictionReport, clamp
from .move_probability_model import MoveProbabilityModel
from .regime_model_trainer import RegimeModelTrainer
from .slippage_prediction_model import SlippagePredictionModel


class AIShadowDecisionEngine:
    """Sandbox-first AI assistant layer.

    It predicts probabilities and quality/risk signals for dashboard and research,
    but cannot approve live orders, promote strategies, override risk, bypass
    governance, or modify broker execution.
    """

    def __init__(self, settings: Any) -> None:
        self.settings = settings
        self.enabled = bool(settings.get("ai_research.enabled", True))
        self.authority = str(settings.get("ai_research.authority", "SHADOW_ONLY")).upper()
        if self.authority not in {"SHADOW_ONLY", "ADVISORY"}:
            self.authority = "SHADOW_ONLY"
        self.min_confidence = float(settings.get("ai_research.min_confidence", 0.55))
        self.store = AIFeatureStore(settings.get("ai_research.feature_store_path", "data/logs/ai_research"))
        self.move_model = MoveProbabilityModel()
        self.entry_model = EntryQualityModel()
        self.exit_model = ExitQualityModel()
        self.slippage_model = SlippagePredictionModel()
        self.drift_monitor = ModelDriftMonitor()
        self.trainer = RegimeModelTrainer()

    def evaluate_feature(self, feature: AIFeatureVector) -> AIPredictionReport:
        if not self.enabled:
            return AIPredictionReport(feature.timestamp, feature.instrument, feature.strategy, feature.mode, status="DISABLED", reason="AI research layer disabled by config.", feature_snapshot=feature.to_dict())
        recent = self.store.recent_features(feature.instrument, int(self.settings.get("ai_research.drift_lookback", 300)))
        calibration = self.trainer.train_summary(recent)
        move = self.move_model.predict(feature, calibration)
        entry = self.entry_model.predict(feature)
        exit_r = self.exit_model.predict(feature)
        slip = self.slippage_model.predict(feature)
        drift = self.drift_monitor.evaluate(feature, recent, float(self.settings.get("ai_research.drift_threshold", 0.35)))
        false_breakout = clamp(0.36 * (1.0 - feature.liquidity_score / 100.0) + 0.28 * (feature.expected_slippage_pct / 3.0) + 0.20 * (feature.premium_decay_risk_score / 100.0) + 0.16 * (1.0 - feature.chart_score / 100.0))
        premium_decay = clamp(feature.premium_decay_risk_score / 100.0)
        confidence = clamp(0.28 * move["regime_probability"] + 0.26 * entry["entry_quality"] + 0.18 * (1.0 - slip["slippage_risk"]) + 0.16 * (1.0 - false_breakout) + 0.12 * (1.0 - premium_decay))
        warnings = []
        blockers = []
        if drift.status == "DRIFT":
            warnings.append("AI feature drift detected; keep AI in shadow/advisory mode and verify market regime manually.")
        if premium_decay >= 0.70:
            warnings.append("AI sees high option premium decay risk.")
        if slip["slippage_risk"] >= 0.65:
            warnings.append("AI sees high slippage risk.")
        if false_breakout >= 0.65:
            warnings.append("AI sees elevated false-breakout probability.")
        recommended = "OBSERVE_ONLY"
        if confidence >= self.min_confidence and entry["entry_quality"] >= 0.62 and slip["slippage_risk"] < 0.60 and false_breakout < 0.62:
            recommended = "SUPPORTS_CORE_DECISION"
        elif exit_r["exit_urgency"] >= 0.65:
            recommended = "REVIEW_EXIT_RISK"
        elif confidence < 0.42:
            recommended = "LOW_CONFIDENCE_OBSERVE"
        reason = self._plain_reason(recommended, confidence, move, entry, slip, false_breakout, premium_decay)
        report = AIPredictionReport(
            timestamp=feature.timestamp,
            instrument=feature.instrument,
            strategy=feature.strategy or "NO_STRATEGY_SELECTED_YET",
            mode=feature.mode,
            authority=self.authority,
            status="SHADOW_RECORDED" if self.authority == "SHADOW_ONLY" else "ADVISORY_RECORDED",
            regime_probability=move["regime_probability"],
            breakout_probability=move["breakout_probability"],
            range_probability=move["range_probability"],
            premium_decay_risk=round(premium_decay, 4),
            slippage_risk=slip["slippage_risk"],
            false_breakout_probability=round(false_breakout, 4),
            entry_quality=entry["entry_quality"],
            exit_urgency=exit_r["exit_urgency"],
            confidence=round(confidence, 4),
            drift_status=drift.status,
            recommended_action=recommended,
            reason=reason,
            blockers=blockers,
            warnings=warnings,
            feature_snapshot=feature.to_dict(),
            dashboard_summary={
                "sample_size": calibration.get("sample_size", 0),
                "calibration_status": calibration.get("status", "NO_EVIDENCE"),
                "drift_score": drift.drift_score,
                "drift_reason": drift.reason,
                "sandbox_rule": "AI cannot place orders, promote strategies, override risk, or bypass governance.",
                "promotion_path": "AI idea → shadow → paper → restricted live → live, each step requiring evidence and human/governance approval.",
            },
        )
        try:
            self.store.append_features(feature)
            self.store.append_prediction(report.to_dict())
        except Exception as exc:
            report.warnings.append(f"AI feature persistence failed: {exc!r}")
        return report

    def evaluate_pipeline(self, **kwargs: Any) -> AIPredictionReport:
        feature = self.store.build_from_pipeline(**kwargs)
        return self.evaluate_feature(feature)

    def _plain_reason(self, action: str, confidence: float, move: Dict[str, float], entry: Dict[str, float], slip: Dict[str, float], false_breakout: float, premium_decay: float) -> str:
        if action == "SUPPORTS_CORE_DECISION":
            return f"AI shadow model agrees with the core setup: confidence {confidence:.2f}, entry quality {entry['entry_quality']:.2f}, breakout probability {move['breakout_probability']:.2f}, and slippage risk {slip['slippage_risk']:.2f}. It is still advisory only."
        if action == "REVIEW_EXIT_RISK":
            return f"AI shadow model sees exit/premium risk building. Premium decay risk {premium_decay:.2f}, false-breakout probability {false_breakout:.2f}, slippage risk {slip['slippage_risk']:.2f}. It cannot force an exit; it asks the core exit engine to review."
        if action == "LOW_CONFIDENCE_OBSERVE":
            return f"AI confidence is low ({confidence:.2f}); it will only observe and collect evidence. Core rule-based gates remain in control."
        return f"AI is observing this setup in sandbox mode. Confidence {confidence:.2f}, entry quality {entry['entry_quality']:.2f}, false-breakout probability {false_breakout:.2f}."
