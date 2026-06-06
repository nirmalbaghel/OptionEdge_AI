from __future__ import annotations

from typing import Any, Dict, List, Optional

from .math_utils import atr_like, clamp, last, safe_float, weighted_average
from .schemas import PredictionSignal


class NextCandleForecastEngine:
    def forecast(self, primary: List[Dict[str, Any]], mtf: Dict[str, Any], option_ctx: Dict[str, Any], chart: Any = None) -> Dict[str, Any]:
        c = last(primary)
        close = safe_float(c.get("close"), safe_float(getattr(chart, "target_level", 0.0), 0.0))
        atr = atr_like(primary)
        mtf_dir = mtf.get("direction", "NEUTRAL")
        opt_dir = option_ctx.get("direction", "NEUTRAL")
        chart_dir = str(getattr(chart, "final_direction", "NEUTRAL")) if chart else "NEUTRAL"
        votes = {"BULLISH": 0.0, "BEARISH": 0.0, "NEUTRAL": 0.0}
        for d, w in [(mtf_dir, 2.0), (opt_dir, 1.2), (chart_dir, 1.6)]:
            votes[d if d in votes else "NEUTRAL"] += w
        bias = max(votes, key=votes.get)
        confidence = clamp(45 + votes[bias] * 9 + abs(safe_float(mtf.get("score"), 50)-50)*0.45)
        if bias == "NEUTRAL" and confidence > 64:
            confidence = 58
        expected_low = close - atr * (0.55 if bias == "BULLISH" else 0.95)
        expected_high = close + atr * (0.95 if bias == "BULLISH" else 0.55)
        if bias == "BEARISH":
            expected_low = close - atr * 0.95; expected_high = close + atr * 0.55
        ctype = "Continuation candle" if mtf_dir == bias and chart_dir == bias else "Confirmation candle"
        if bias == "NEUTRAL": ctype = "Sideways / indecision candle"
        return {"bias": bias, "confidence": round(confidence/100, 2), "confidence_pct": round(confidence, 2), "type": ctype, "low": round(expected_low, 2) if close else None, "high": round(expected_high, 2) if close else None, "atr": atr}


class BreakoutPredictionEngine:
    def evaluate(self, primary: List[Dict[str, Any]], mtf: Dict[str, Any], chart: Any = None) -> PredictionSignal:
        frames = mtf.get("frames", {})
        p = frames.get("5m") or frames.get("3m") or next(iter(frames.values()), {}) if frames else {}
        compression = bool(p.get("compression"))
        expansion = bool(p.get("expansion"))
        vol_ratio = safe_float(p.get("volume_ratio"), 1.0)
        breakout_score = safe_float(getattr(chart, "breakout_score", 0.0), 0.0) if chart else 0.0
        score = 42 + (18 if compression else 0) + (16 if expansion else 0) + min(14, max(0, vol_ratio-1)*18) + breakout_score*0.25
        direction = mtf.get("direction", "NEUTRAL")
        reasons = []
        if compression: reasons.append("Range compression before possible breakout")
        if expansion: reasons.append("Range expansion already started")
        if vol_ratio >= 1.2: reasons.append("Volume supports breakout attempt")
        if breakout_score: reasons.append(f"Chart breakout score {breakout_score:.1f}")
        return PredictionSignal("Breakout Prediction", direction, round(clamp(score),2), round(clamp(score)/100,2), "ADVISORY", "Breakout chance shows whether market may leave the current range.", reasons or ["No strong breakout evidence"], {"probability": round(clamp(score),2)})


class FakeoutTrapEngine:
    def evaluate(self, primary: List[Dict[str, Any]], mtf: Dict[str, Any], option_ctx: Dict[str, Any]) -> PredictionSignal:
        frames = mtf.get("frames", {})
        p = frames.get("5m") or next(iter(frames.values()), {}) if frames else {}
        rejection = str(p.get("rejection", "NONE"))
        vol_ratio = safe_float(p.get("volume_ratio"), 1.0)
        dirn = mtf.get("direction", "NEUTRAL")
        opt_dir = option_ctx.get("direction", "NEUTRAL")
        score = 30.0
        reasons = []
        if rejection != "NONE": score += 24; reasons.append("Large wick/rejection near active level")
        if vol_ratio < 0.8: score += 20; reasons.append("Move has weak volume support")
        if opt_dir != "NEUTRAL" and opt_dir != dirn: score += 24; reasons.append("Option-chain side conflicts with price direction")
        if p.get("inside_candle"): score += 8; reasons.append("Inside candle can trap early entries")
        level = "HIGH" if score >= 70 else "MEDIUM" if score >= 48 else "LOW"
        return PredictionSignal("Fakeout / Trap Risk", "NEUTRAL", round(clamp(score),2), round(clamp(score)/100,2), "RISK", f"Fake breakout trap risk is {level.lower()}.", reasons or ["No major fakeout evidence"], {"risk": level})


class ReversalPredictionEngine:
    def evaluate(self, mtf: Dict[str, Any]) -> PredictionSignal:
        frames = mtf.get("frames", {})
        score = 28.0; reasons: List[str] = []
        for tf, f in frames.items():
            rej = str(f.get("rejection", "NONE"))
            if rej != "NONE":
                score += 7 * safe_float(f.get("weight"), 1.0); reasons.append(f"{tf} rejection candle")
            if safe_float(f.get("range_ratio"), 1.0) > 1.6 and safe_float(f.get("volume_ratio"),1) > 1.4:
                score += 6; reasons.append(f"{tf} possible exhaustion candle")
        level = "HIGH" if score >= 70 else "MEDIUM" if score >= 48 else "LOW"
        return PredictionSignal("Reversal Risk", "NEUTRAL", round(clamp(score),2), round(clamp(score)/100,2), "RISK", f"Reversal risk is {level.lower()}.", reasons or ["No strong reversal signal"], {"risk": level})


class ContinuationPredictionEngine:
    def evaluate(self, mtf: Dict[str, Any], fakeout: PredictionSignal, reversal: PredictionSignal) -> PredictionSignal:
        score = safe_float(mtf.get("confidence"), 50.0) - safe_float(fakeout.score)*0.22 - safe_float(reversal.score)*0.18 + 18
        direction = mtf.get("direction", "NEUTRAL")
        if direction == "NEUTRAL": score -= 18
        return PredictionSignal("Trend Continuation", direction, round(clamp(score),2), round(clamp(score)/100,2), "ADVISORY", "Existing move continuation probability.", list(mtf.get("reasons", [])), {"probability": round(clamp(score),2)})


class RangeRegimeEngine:
    def evaluate(self, mtf: Dict[str, Any], breakout: PredictionSignal) -> PredictionSignal:
        frames = mtf.get("frames", {})
        compressed = sum(1 for f in frames.values() if f.get("compression"))
        mixed = mtf.get("direction") == "NEUTRAL"
        score = 28 + compressed * 12 + (22 if mixed else 0) - safe_float(breakout.score)*0.18
        level = "HIGH" if score >= 70 else "MEDIUM" if score >= 48 else "LOW"
        return PredictionSignal("Range / Sideways Risk", "NEUTRAL", round(clamp(score),2), round(clamp(score)/100,2), "RISK", f"Sideways/range market risk is {level.lower()}.", ["Mixed MTF" if mixed else "Some trend visible", f"Compressed timeframes: {compressed}"], {"probability": round(clamp(score),2), "risk": level})


class VolatilityPredictionEngine:
    def evaluate(self, mtf: Dict[str, Any], option_ctx: Dict[str, Any]) -> PredictionSignal:
        frames = mtf.get("frames", {})
        expansion = sum(1 for f in frames.values() if f.get("expansion"))
        compression = sum(1 for f in frames.values() if f.get("compression"))
        vol_state = str(option_ctx.get("volatility_state", "UNKNOWN"))
        score = 35 + expansion * 11 + compression * 7
        if vol_state in {"FAVOR_BUYING", "IV_EXPANSION", "HIGH_IV"}: score += 15
        if vol_state in {"FAVOR_SELLING", "IV_CONTRACTION"}: score -= 8
        return PredictionSignal("Volatility Expansion", "NEUTRAL", round(clamp(score),2), round(clamp(score)/100,2), "ADVISORY", "Movement size may expand soon." if score >= 55 else "Movement size may stay controlled.", [f"Expansion frames: {expansion}", f"Compression frames: {compression}", f"Vol state: {vol_state}"], {"probability": round(clamp(score),2)})


class PremiumMomentumEngine:
    def evaluate(self, mtf: Dict[str, Any], option_ctx: Dict[str, Any], vol_signal: PredictionSignal) -> PredictionSignal:
        direction = mtf.get("direction", "NEUTRAL")
        side = "CE" if direction == "BULLISH" else "PE" if direction == "BEARISH" else "NONE"
        score = safe_float(mtf.get("confidence"), 50)*0.45 + safe_float(option_ctx.get("quality_score"),50)*0.25 + safe_float(vol_signal.score)*0.30
        decay = option_ctx.get("premium_decay_risk", "MEDIUM")
        if decay == "HIGH": score -= 22
        elif decay == "LOW": score += 6
        return PredictionSignal("Option Premium Momentum", direction, round(clamp(score),2), round(clamp(score)/100,2), "ADVISORY", f"{side} premium momentum looks {'supportive' if score>=60 else 'weak/unclear'}.", option_ctx.get("reasons", []), {"side": side, "premium_decay_risk": decay})


class EntryExitQualityEngine:
    def evaluate_entry(self, mtf: Dict[str, Any], breakout: PredictionSignal, fakeout: PredictionSignal, continuation: PredictionSignal, premium: PredictionSignal, range_sig: PredictionSignal) -> PredictionSignal:
        score = weighted_average([
            (safe_float(mtf.get("confidence"),50), 1.35), (safe_float(continuation.score), 1.0), (safe_float(premium.score), 1.0),
            (100-safe_float(fakeout.score), 1.1), (100-safe_float(range_sig.score), 0.9), (safe_float(breakout.score), 0.55)
        ], 50.0)
        grade = "A" if score >= 78 else "B" if score >= 64 else "C" if score >= 52 else "AVOID"
        return PredictionSignal("Entry Quality", mtf.get("direction", "NEUTRAL"), round(clamp(score),2), round(clamp(score)/100,2), "DECISION_SUPPORT", f"Entry quality grade is {grade}.", ["Combines MTF, premium, fakeout, range and continuation quality"], {"grade": grade})

    def evaluate_exit(self, reversal: PredictionSignal, fakeout: PredictionSignal, premium: PredictionSignal, open_position: Optional[Dict[str, Any]] = None) -> PredictionSignal:
        score = weighted_average([(safe_float(reversal.score),1.1),(safe_float(fakeout.score),0.9),(100-safe_float(premium.score),0.8)],50)
        level = "HIGH" if score >= 68 else "MEDIUM" if score >= 48 else "LOW"
        reasons = ["Momentum weakening / reversal / premium risk combined"]
        if open_position: reasons.append("Open position exists, so exit warning is active")
        return PredictionSignal("Exit / Profit Booking Risk", "NEUTRAL", round(clamp(score),2), round(clamp(score)/100,2), "RISK", f"Exit or profit-booking risk is {level.lower()}.", reasons, {"risk": level})


class StoplossTradeFailureEngine:
    def evaluate(self, mtf: Dict[str, Any], fakeout: PredictionSignal, premium: PredictionSignal, invalidation_level: Optional[float]) -> Dict[str, PredictionSignal]:
        sl_score = safe_float(fakeout.score)*0.65 + (100-safe_float(premium.score))*0.35
        sl_level = "VULNERABLE" if sl_score >= 62 else "NORMAL" if sl_score >= 42 else "SAFE"
        fail_score = weighted_average([(safe_float(fakeout.score),1.0),(100-safe_float(premium.score),1.1),(50 if mtf.get("direction") != "NEUTRAL" else 70,0.8)],50)
        fail_level = "HIGH" if fail_score >= 68 else "MEDIUM" if fail_score >= 48 else "LOW"
        return {
            "stoploss": PredictionSignal("Stop-Loss Survival", "NEUTRAL", round(clamp(sl_score),2), round(clamp(sl_score)/100,2), "RISK", f"Stop-loss safety: {sl_level.lower()}.", ["Avoid obvious wick/liquidity zones for SL"], {"safety": sl_level, "suggested_invalidation_level": invalidation_level}),
            "failure": PredictionSignal("Trade Failure Risk", "NEUTRAL", round(clamp(fail_score),2), round(clamp(fail_score)/100,2), "RISK", f"Trade failure risk is {fail_level.lower()}.", ["Combines fakeout risk and option premium response"], {"risk": fail_level})
        }
