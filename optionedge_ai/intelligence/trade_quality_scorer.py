from __future__ import annotations

from typing import Iterable

from .models import IntelligenceCheck
from .utils import clamp


class TradeQualityScorer:
    """Compulsory 100-point trade quality score.

    Weights are locked per user requirement:
    Trend confirmation 20, Momentum 15, OI S/R 15, Volume 10,
    Option premium safety 15, Risk-reward 15, Entry timing 10.
    """

    WEIGHTS = {
        "trend_confirmation": 20,
        "momentum": 15,
        "oi_support_resistance": 15,
        "volume_confirmation": 10,
        "option_premium_safety": 15,
        "risk_reward_quality": 15,
        "entry_timing": 10,
    }

    def score(self, mtf: IntelligenceCheck, market: IntelligenceCheck, orderflow: IntelligenceCheck, premium: IntelligenceCheck, risk: IntelligenceCheck | None, entry: IntelligenceCheck | None) -> IntelligenceCheck:
        # Normalize each engine score into its weighted bucket.
        trend = self._bucket(max(mtf.score, market.score), self.WEIGHTS["trend_confirmation"])
        momentum = self._bucket(mtf.metrics.get("mtf_alignment_score", mtf.score), self.WEIGHTS["momentum"])
        oi = self._bucket(orderflow.score, self.WEIGHTS["oi_support_resistance"])
        volume = self._bucket(orderflow.metrics.get("volume_score", 50), self.WEIGHTS["volume_confirmation"])
        premium_score = self._bucket(premium.score, self.WEIGHTS["option_premium_safety"])
        rr_score = self._bucket(risk.score if risk else 50, self.WEIGHTS["risk_reward_quality"])
        entry_score = self._bucket(entry.score if entry else 50, self.WEIGHTS["entry_timing"])
        total = round(trend + momentum + oi + volume + premium_score + rr_score + entry_score, 2)
        hard_reasons = []
        warnings = []
        for chk in (mtf, market, orderflow, premium, risk, entry):
            if not chk:
                continue
            if not chk.approved:
                hard_reasons.extend(chk.reasons)
            warnings.extend(chk.warnings)
        if total < 75:
            hard_reasons.append(f"Trade quality score {total}/100 is below 75 hard threshold")
        action = "REJECT" if hard_reasons else ("WATCH" if total < 85 else "ALLOW")
        return IntelligenceCheck(
            name="trade_quality_scorer",
            approved=not hard_reasons,
            action=action,
            score=total,
            severity="BLOCK" if hard_reasons else ("WARN" if total < 85 or warnings else "INFO"),
            reasons=hard_reasons or [f"Trade quality score {total}/100 passed"],
            warnings=warnings,
            metrics={
                "trend_confirmation": round(trend, 2),
                "momentum": round(momentum, 2),
                "oi_support_resistance": round(oi, 2),
                "volume_confirmation": round(volume, 2),
                "option_premium_safety": round(premium_score, 2),
                "risk_reward_quality": round(rr_score, 2),
                "entry_timing": round(entry_score, 2),
                "total": total,
                "decision_rule": "<75 reject, 75-84 watch/paper-only, >=85 valid candidate",
            },
        )

    def _bucket(self, raw_score, weight: float) -> float:
        try:
            value = float(raw_score)
        except Exception:
            value = 50.0
        return clamp(value, 0, 100) / 100.0 * weight
