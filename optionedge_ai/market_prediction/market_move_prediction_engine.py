from __future__ import annotations

from datetime import datetime
from uuid import uuid4
from typing import Any, Dict, List, Optional

from .core_engines import (
    BreakoutPredictionEngine, ContinuationPredictionEngine, EntryExitQualityEngine,
    FakeoutTrapEngine, NextCandleForecastEngine, PremiumMomentumEngine,
    RangeRegimeEngine, ReversalPredictionEngine, StoplossTradeFailureEngine,
    VolatilityPredictionEngine,
)
from .dashboard_translator import DashboardTranslator
from .mtf_state_builder import MTFStateBuilder
from .option_context_builder import OptionContextBuilder
from .schemas import MarketPredictionInput, MarketPredictionReport, PredictionSignal, SCHEMA_VERSION
from .math_utils import clamp, last, safe_float, weighted_average


class MarketMovePredictionEngine:
    """Probabilistic prediction layer for OptionEdge_AI.

    It is a decision-support layer. It never places orders. It creates: next candle
    forecast, market move bias, breakout/fakeout/reversal/continuation/range,
    volatility, premium momentum, entry quality, exit risk, SL survival, failure risk
    and no-trade permission impact.
    """

    def __init__(self, config: Optional[Dict[str, Any]] = None) -> None:
        self.config = config or {}
        self.primary_timeframe = self.config.get("primary_timeframe", "5m")
        self.mtf_builder = MTFStateBuilder()
        self.option_builder = OptionContextBuilder()
        self.next_candle = NextCandleForecastEngine()
        self.breakout = BreakoutPredictionEngine()
        self.fakeout = FakeoutTrapEngine()
        self.reversal = ReversalPredictionEngine()
        self.continuation = ContinuationPredictionEngine()
        self.range_engine = RangeRegimeEngine()
        self.volatility = VolatilityPredictionEngine()
        self.premium = PremiumMomentumEngine()
        self.entry_exit = EntryExitQualityEngine()
        self.stop_fail = StoplossTradeFailureEngine()
        self.translator = DashboardTranslator()

    def predict(self, payload: MarketPredictionInput) -> MarketPredictionReport:
        mtf = self.mtf_builder.build(payload.mtf_candles or {})
        option_ctx = self.option_builder.build(payload.chain, payload.volatility)
        primary = (payload.mtf_candles or {}).get(self.primary_timeframe) or self._best_primary(payload.mtf_candles or {})
        next_fc = self.next_candle.forecast(primary, mtf, option_ctx, payload.chart)
        breakout = self.breakout.evaluate(primary, mtf, payload.chart)
        fakeout = self.fakeout.evaluate(primary, mtf, option_ctx)
        reversal = self.reversal.evaluate(mtf)
        continuation = self.continuation.evaluate(mtf, fakeout, reversal)
        range_sig = self.range_engine.evaluate(mtf, breakout)
        vol_sig = self.volatility.evaluate(mtf, option_ctx)
        premium = self.premium.evaluate(mtf, option_ctx, vol_sig)
        entry = self.entry_exit.evaluate_entry(mtf, breakout, fakeout, continuation, premium, range_sig)
        exit_sig = self.entry_exit.evaluate_exit(reversal, fakeout, premium, payload.open_position)
        invalidation = self._invalidation(primary, mtf.get("direction"), payload.chart)
        confirmation = self._confirmation(primary, mtf.get("direction"), payload.chart)
        sl_fail = self.stop_fail.evaluate(mtf, fakeout, premium, invalidation)
        no_trade_score = weighted_average([
            (safe_float(range_sig.score), 1.0), (safe_float(fakeout.score), 1.25),
            (safe_float(reversal.score), 0.85), (100-safe_float(entry.score), 1.2),
        ], 50.0)
        no_trade_risk = self._risk_level(no_trade_score)
        permission = self._permission(entry, fakeout, range_sig, premium, no_trade_score)
        move_bias, move_conf = self._market_move(mtf, option_ctx, continuation, premium)
        trend_strength = self._trend_strength(mtf.get("confidence", 50), continuation.score)
        regime = self._regime(range_sig, vol_sig, mtf)
        signals = [breakout, fakeout, reversal, continuation, range_sig, vol_sig, premium, entry, exit_sig, sl_fail["stoploss"], sl_fail["failure"]]
        reasons = self._top_reasons(mtf, option_ctx, signals)
        expected_behavior = self._expected_behavior(move_bias, continuation, fakeout, range_sig)
        plain_summary = self._plain_summary(move_bias, permission, no_trade_risk, entry.metadata.get("grade"), fakeout.metadata.get("risk"))
        simple_action = self._simple_action(permission, fakeout.metadata.get("risk"), premium.metadata.get("premium_decay_risk"))
        report = MarketPredictionReport(
            schema_version=SCHEMA_VERSION,
            prediction_id=f"MP-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid4().hex[:8]}",
            timestamp=datetime.now().isoformat(timespec="seconds"),
            instrument=payload.instrument,
            primary_timeframe=self.primary_timeframe,
            next_candle_bias=next_fc["bias"],
            next_candle_confidence=next_fc["confidence"],
            next_candle_type=next_fc["type"],
            expected_range_low=next_fc["low"],
            expected_range_high=next_fc["high"],
            market_move_bias=move_bias,
            market_move_confidence=round(move_conf, 2),
            market_regime=regime,
            trend_strength=trend_strength,
            breakout_probability=breakout.metadata.get("probability", breakout.score),
            fakeout_risk=fakeout.metadata.get("risk", self._risk_level(fakeout.score)),
            reversal_risk=reversal.metadata.get("risk", self._risk_level(reversal.score)),
            continuation_probability=continuation.metadata.get("probability", continuation.score),
            range_bound_probability=range_sig.metadata.get("probability", range_sig.score),
            volatility_expansion_probability=vol_sig.metadata.get("probability", vol_sig.score),
            premium_decay_risk=premium.metadata.get("premium_decay_risk", option_ctx.get("premium_decay_risk", "MEDIUM")),
            premium_momentum_side=premium.metadata.get("side", "NONE"),
            entry_quality_grade=entry.metadata.get("grade", "C"),
            entry_quality_score=entry.score,
            exit_risk=exit_sig.metadata.get("risk", self._risk_level(exit_sig.score)),
            stoploss_safety=sl_fail["stoploss"].metadata.get("safety", "NORMAL"),
            trade_failure_risk=sl_fail["failure"].metadata.get("risk", "MEDIUM"),
            no_trade_risk=no_trade_risk,
            trade_permission_impact=permission,
            invalidation_level=invalidation,
            confirmation_level=confirmation,
            expected_behavior=expected_behavior,
            plain_summary=plain_summary,
            simple_action=simple_action,
            key_reasons=reasons,
            warnings=self._warnings(signals, permission),
            signals=signals,
            mtf_alignment=mtf,
            module_scores={s.name: {"score": s.score, "confidence": s.confidence, "direction": s.direction, **s.metadata} for s in signals},
            dashboard_cards=[],
            metadata={"option_context": option_ctx, "source": "OptionEdge_AI Market Prediction Intelligence", "direct_order_execution": False},
        )
        report.dashboard_cards = self.translator.build_cards(report.to_dict())
        return report

    def _best_primary(self, mtf: Dict[str, List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
        for tf in ("5m", "3m", "1m", "15m", "30m", "1h", "1D"):
            if mtf.get(tf): return mtf[tf]
        return next(iter(mtf.values()), []) if mtf else []

    def _invalidation(self, candles: List[Dict[str, Any]], direction: str, chart: Any) -> Optional[float]:
        val = safe_float(getattr(chart, "invalidation_level", 0.0), 0.0) if chart else 0.0
        if val: return round(val, 2)
        c = last(candles)
        if not c: return None
        return round(safe_float(c.get("low")) if direction == "BULLISH" else safe_float(c.get("high")) if direction == "BEARISH" else safe_float(c.get("close")), 2)

    def _confirmation(self, candles: List[Dict[str, Any]], direction: str, chart: Any) -> Optional[float]:
        val = safe_float(getattr(chart, "target_level", 0.0), 0.0) if chart else 0.0
        if val: return round(val, 2)
        c = last(candles)
        if not c: return None
        return round(safe_float(c.get("high")) if direction == "BULLISH" else safe_float(c.get("low")) if direction == "BEARISH" else safe_float(c.get("close")), 2)

    def _risk_level(self, score: float) -> str:
        return "HIGH" if safe_float(score) >= 68 else "MEDIUM" if safe_float(score) >= 45 else "LOW"

    def _permission(self, entry: PredictionSignal, fakeout: PredictionSignal, range_sig: PredictionSignal, premium: PredictionSignal, no_trade_score: float) -> str:
        grade = entry.metadata.get("grade", "C")
        if no_trade_score >= 72 or grade == "AVOID": return "BLOCK_NO_TRADE"
        if fakeout.metadata.get("risk") == "HIGH": return "WAIT_FOR_CONFIRMATION"
        if premium.metadata.get("premium_decay_risk") == "HIGH" and grade not in {"A"}: return "REDUCE_OR_WAIT"
        if grade in {"A", "B"} and no_trade_score < 58: return "ALLOW"
        return "WAIT_FOR_CONFIRMATION"

    def _market_move(self, mtf: Dict[str, Any], option_ctx: Dict[str, Any], continuation: PredictionSignal, premium: PredictionSignal) -> tuple[str, float]:
        direction = mtf.get("direction", "NEUTRAL")
        opt = option_ctx.get("direction", "NEUTRAL")
        if direction == opt and direction != "NEUTRAL":
            conf = weighted_average([(mtf.get("confidence",50),1.2),(option_ctx.get("score",50),0.8),(continuation.score,0.8),(premium.score,0.6)],50)
            return direction, clamp(conf)
        if direction != "NEUTRAL":
            conf = weighted_average([(mtf.get("confidence",50),1.0),(continuation.score,0.7),(premium.score,0.5)],50) - (8 if opt not in {direction,"NEUTRAL"} else 0)
            return direction, clamp(conf)
        return "NEUTRAL", clamp(weighted_average([(50,1),(premium.score,0.5)],50))

    def _trend_strength(self, mtf_conf: float, cont_score: float) -> str:
        s = weighted_average([(mtf_conf,1),(cont_score,1)],50)
        return "STRONG" if s >= 72 else "MODERATE" if s >= 55 else "WEAK"

    def _regime(self, range_sig: PredictionSignal, vol_sig: PredictionSignal, mtf: Dict[str, Any]) -> str:
        if range_sig.score >= 68: return "RANGE_BOUND"
        if vol_sig.score >= 70 and mtf.get("direction") != "NEUTRAL": return "TRENDING_VOLATILE"
        if vol_sig.score >= 70: return "VOLATILITY_EXPANSION"
        if mtf.get("direction") != "NEUTRAL": return "TRENDING"
        return "CHOPPY_WAIT"

    def _top_reasons(self, mtf: Dict[str, Any], option_ctx: Dict[str, Any], signals: List[PredictionSignal]) -> List[str]:
        reasons = list(mtf.get("reasons", [])) + list(option_ctx.get("reasons", []))
        for s in sorted(signals, key=lambda x: abs(x.score-50), reverse=True)[:5]:
            reasons.extend(s.reasons[:2])
        seen = []
        for r in reasons:
            if r and r not in seen: seen.append(r)
        return seen[:10]

    def _warnings(self, signals: List[PredictionSignal], permission: str) -> List[str]:
        out = []
        for s in signals:
            if s.impact == "RISK" and s.score >= 68:
                out.append(f"{s.name}: high")
        if permission != "ALLOW": out.append(f"Trade permission impact: {permission}")
        return out[:8]

    def _expected_behavior(self, bias: str, continuation: PredictionSignal, fakeout: PredictionSignal, range_sig: PredictionSignal) -> str:
        if range_sig.score >= 68: return "Range/choppy behavior likely; avoid chasing first move."
        if fakeout.score >= 68: return "Move may first trap traders; wait for candle close confirmation."
        if continuation.score >= 62 and bias != "NEUTRAL": return f"{bias.title()} continuation attempt likely if confirmation level holds."
        return "Mixed behavior; wait for clean confirmation."

    def _plain_summary(self, bias: str, permission: str, no_trade: str, grade: str, fakeout: str) -> str:
        return f"Market mood: {bias}. Entry grade: {grade}. Fakeout risk: {fakeout}. No-trade risk: {no_trade}. Permission: {permission}."

    def _simple_action(self, permission: str, fakeout: str, decay: str) -> str:
        if permission == "ALLOW": return "Trade setup looks clean; entry is still better after candle confirmation."
        if permission == "BLOCK_NO_TRADE": return "Avoid trading right now. Market conditions are confusing or risky."
        if fakeout == "HIGH": return "Do not jump on the first breakout candle; wait for close confirmation."
        if decay == "HIGH": return "Avoid option buying or reduce size because premium decay risk is high."
        return "Wait mode: setup is developing; avoid entry without confirmation."
