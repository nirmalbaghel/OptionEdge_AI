from __future__ import annotations

from typing import Any, Dict

from .models import IntelligenceCheck
from .utils import clamp, safe_float


class AdaptiveThresholdEngine:
    """Computes market-condition-aware approval thresholds.

    The threshold is not manually guessed. It is derived from market context:
    trend day quality, lunch context, continuation permission, event/liquidity
    risk, premium/risk quality, and whether the final gate is execution-ready.
    """

    def evaluate(self, *, quality_score: float, base_watch_score: float, base_execute_score: float, final_gate_ready: bool, trend_day: IntelligenceCheck, lunch_context: IntelligenceCheck, continuation: IntelligenceCheck, market_check: IntelligenceCheck, premium_check: IntelligenceCheck, risk_check: IntelligenceCheck | None, entry_check: IntelligenceCheck | None, order_check: IntelligenceCheck | None, chain: Any = None, prediction: Dict[str, Any] | None = None) -> IntelligenceCheck:
        prediction = prediction or {}
        q = safe_float(quality_score, 0)
        trend_type = str(trend_day.metrics.get("trend_day_type", "NORMAL_DAY"))
        trend_score = safe_float(trend_day.score, 0)
        lunch_ctx = str(lunch_context.metrics.get("lunch_context", "UNKNOWN"))
        cont_action = str(continuation.action or "")
        cont_score = safe_float(continuation.score, 0)
        liquidity = safe_float(getattr(chain, "liquidity_score", 55), 55)
        spread = safe_float(getattr(chain, "spread_score", 55), 55)
        premium_score = safe_float(premium_check.score, 50)
        risk_score = safe_float(risk_check.score if risk_check else 72, 72)
        entry_score = safe_float(entry_check.score if entry_check else 70, 70)
        order_score = safe_float(order_check.score if order_check else 60, 60)
        no_trade_risk = str(prediction.get("no_trade_risk") or "").upper()
        fakeout = str(prediction.get("fakeout_risk") or "").upper()
        event_like = any("EVENT" in str(r).upper() for r in market_check.reasons + market_check.warnings)

        watch_threshold = float(base_watch_score)
        execute_threshold = float(base_execute_score)
        threshold_reason = "Normal market baseline"
        hard_block = False

        if liquidity < 35 or spread < 35:
            hard_block = True
            watch_threshold = 101.0
            execute_threshold = 101.0
            threshold_reason = "Low liquidity/spread quality: no trade"
        elif event_like or no_trade_risk in {"HIGH", "VERY_HIGH", "EXTREME"}:
            watch_threshold = max(watch_threshold, 82.0)
            execute_threshold = max(execute_threshold, 88.0)
            threshold_reason = "Event/no-trade risk requires higher threshold"
        elif lunch_ctx == "TRUE_LUNCH_CHOP":
            watch_threshold = max(watch_threshold, 80.0)
            execute_threshold = max(execute_threshold, 88.0)
            threshold_reason = "True lunch chop requires stronger confirmation"
        elif trend_type.startswith("STRONG_") and continuation.approved and cont_action in {"ALLOW", "ALLOW_REDUCED_SIZE"}:
            # Market-decided reduction: only if every protective context is acceptable.
            strength_bonus = min(max(trend_score - 72.0, 0.0) * 0.12 + max(cont_score - 72.0, 0.0) * 0.10, 4.0)
            safety_drag = 0.0
            safety_drag += 3.0 if premium_score < 58 else 0.0
            safety_drag += 3.0 if risk_score < 65 else 0.0
            safety_drag += 2.0 if entry_score < 62 else 0.0
            safety_drag += 2.0 if order_score < 55 else 0.0
            safety_drag += 4.0 if fakeout in {"MEDIUM", "HIGH", "VERY_HIGH", "EXTREME"} else 0.0
            reduced_floor = clamp(72.0 - strength_bonus + safety_drag, 68.0, 78.0)
            watch_threshold = min(watch_threshold, reduced_floor)
            execute_threshold = min(execute_threshold, max(reduced_floor, 72.0))
            threshold_reason = "Strong trend continuation with protective gates passed"
        elif trend_type.startswith("MODERATE_") and continuation.action == "WAIT_FOR_CONFIRMATION":
            watch_threshold = max(watch_threshold, 76.0)
            execute_threshold = max(execute_threshold, 84.0)
            threshold_reason = "Moderate trend requires confirmation before execution"

        required = execute_threshold if final_gate_ready else watch_threshold
        approved = (not hard_block) and q >= required
        action = "ALLOW" if approved else "WAIT" if q >= max(required - 5.0, 0.0) and not hard_block else "REJECT"
        if approved and cont_action == "ALLOW_REDUCED_SIZE" and execute_threshold < float(base_execute_score):
            action = "ALLOW_REDUCED_SIZE"

        return IntelligenceCheck(
            name="adaptive_threshold_engine",
            approved=approved,
            action=action,
            score=round(clamp(q / required * 100.0 if required and required <= 100 else 0.0), 2),
            severity="INFO" if approved else ("WARN" if action == "WAIT" else "BLOCK"),
            reasons=[f"Required score={round(required,2)}, actual={round(q,2)}. {threshold_reason}"] if not approved else [f"Adaptive threshold passed: actual={round(q,2)}, required={round(required,2)}. {threshold_reason}"],
            warnings=[] if approved else ["Do not lower threshold manually; wait for market context to improve"],
            metrics={
                "required_score": round(required, 2),
                "required_watch_score": round(watch_threshold, 2),
                "required_execute_score": round(execute_threshold, 2),
                "base_watch_score": round(float(base_watch_score), 2),
                "base_execute_score": round(float(base_execute_score), 2),
                "threshold_mode": threshold_reason,
                "final_gate_ready": final_gate_ready,
                "quality_score": round(q, 2),
                "trend_day_type": trend_type,
                "trend_day_score": round(trend_score, 2),
                "lunch_context": lunch_ctx,
                "continuation_action": cont_action,
                "continuation_score": round(cont_score, 2),
                "liquidity_score": round(liquidity, 2),
                "spread_score": round(spread, 2),
                "premium_score": round(premium_score, 2),
                "risk_score": round(risk_score, 2),
                "entry_score": round(entry_score, 2),
                "orderflow_score": round(order_score, 2),
                "hard_block": hard_block,
            },
        )
