from __future__ import annotations
from datetime import datetime
from typing import Any, Dict, List

from .volatility_surface_builder import VolatilitySurfaceBuilder
from .skew_curve_engine import SkewCurveEngine
from .term_structure_engine import TermStructureEngine
from .iv_rank_percentile_engine import IVRankPercentileEngine
from .realized_vs_implied_engine import RealizedVsImpliedEngine
from .variance_risk_premium_engine import VarianceRiskPremiumEngine
from .vol_regime_classifier import VolRegimeClassifier
from .vol_crush_risk_engine import VolCrushRiskEngine
from .expected_move_engine import ExpectedMoveEngine
from .models import VolatilityIntelligenceSnapshot


class VolatilityIntelligenceEngine:
    """Institution-grade volatility, skew, term-structure and expected-move layer.

    It is deterministic, replay-safe and uses only live/replay chain/candle data
    provided by the current runtime. It does not inject dummy or static volatility.
    """

    def __init__(self, settings: Any = None) -> None:
        self.settings = settings
        get = getattr(settings, "get", lambda k, d=None: d)
        self.enabled = bool(get("volatility_intelligence.enabled", True))
        self.fail_closed = bool(get("volatility_intelligence.fail_closed", True))
        self.min_surface_quality = float(get("volatility_intelligence.min_surface_quality", 45.0))
        self.min_points = int(get("volatility_intelligence.min_surface_points", 6))
        self.surface = VolatilitySurfaceBuilder(float(get("greeks.risk_free_rate", 0.065)), float(get("volatility_intelligence.min_point_quality", 35.0)))
        self.skew_engine = SkewCurveEngine()
        self.term_engine = TermStructureEngine()
        self.iv_rank_engine = IVRankPercentileEngine(get("volatility_intelligence.history_path", "data/logs/volatility_intelligence"), int(get("volatility_intelligence.min_iv_history_samples", 20)))
        self.ri_engine = RealizedVsImpliedEngine()
        self.vrp_engine = VarianceRiskPremiumEngine()
        self.regime_engine = VolRegimeClassifier()
        self.crush_engine = VolCrushRiskEngine()
        self.em_engine = ExpectedMoveEngine()

    def evaluate(self, *, instrument: str, market: Any, chain: Any, mtf: Dict[str, Any] | None = None, news: Any = None) -> VolatilityIntelligenceSnapshot:
        spot = float(getattr(market, "spot_price", 0.0) or getattr(chain, "spot_price", 0.0) or 0.0)
        if not self.enabled:
            return VolatilityIntelligenceSnapshot.blocked(instrument, spot, "VOLATILITY_INTELLIGENCE_DISABLED")
        surfaces = self.surface.build(chain)
        if not surfaces:
            return self._maybe_block(instrument, spot, "VOL_SURFACE_UNAVAILABLE", [])
        front = surfaces[0]
        if not front.atm_iv or front.quality_score < self.min_surface_quality or front.liquid_points < self.min_points:
            return self._maybe_block(instrument, spot, f"VOL_SURFACE_QUALITY_FAIL:quality={front.quality_score},points={front.liquid_points}", front.warnings)
        skew = self.skew_engine.evaluate(front)
        term = self.term_engine.evaluate(surfaces)
        iv_rank = self.iv_rank_engine.evaluate(instrument, float(front.atm_iv or 0.0))
        ri = self.ri_engine.evaluate(instrument, float(front.atm_iv or 0.0), mtf, [getattr(market, "day_low", spot) or spot, getattr(market, "day_open", spot) or spot, spot])
        vrp = self.vrp_engine.evaluate(ri.implied_vol, ri.realized_vol)
        regime = self.regime_engine.classify(iv_rank, ri, skew, term)
        crush = self.crush_engine.evaluate(iv_rank, term, getattr(news, "event_score", None))
        em = self.em_engine.evaluate(spot, float(front.atm_iv or 0.0), front.dte_days)
        anomaly = self._surface_anomaly_score(front)
        recommendation = self._strategy_recommendation(regime, skew, term, crush, ri)
        warnings = list(dict.fromkeys(front.warnings + skew.warnings + term.warnings + iv_rank.warnings + ri.warnings))
        approved = True
        primary = "Volatility intelligence approved"
        if anomaly >= 80:
            primary = "VOL_SURFACE_ANOMALY_EXTREME"
            approved = False if self.fail_closed else True
        if crush["vol_crush_risk"] in {"HIGH", "EXTREME"} and term.term_state == "FRONT_IV_INVERSION":
            warnings.append("FRONT_IV_INVERSION_VOL_CRUSH_RISK")
        return VolatilityIntelligenceSnapshot(
            timestamp=datetime.now().isoformat(), instrument=instrument, spot=spot, approved=approved, status="APPROVED" if approved else "BLOCKED", severity="INFO" if approved else "BLOCK",
            vol_risk=regime["vol_risk"], vol_regime=regime["vol_regime"], volatility_score=regime["volatility_score"],
            atm_iv=round(float(front.atm_iv or 0.0), 6), iv_rank=iv_rank.iv_rank, iv_percentile=iv_rank.iv_percentile,
            realized_vol=ri.realized_vol, implied_realized_spread=ri.spread, expected_move_pct=em["expected_move_pct"], expected_move_low=em["expected_move_low"], expected_move_high=em["expected_move_high"],
            put_skew=skew.put_skew, call_skew=skew.call_skew, term_structure_state=term.term_state, vol_crush_probability=crush["vol_crush_probability"], surface_anomaly_score=anomaly,
            strategy_recommendation=recommendation, primary_reason=primary, reasons=[primary, *regime["reasons"], skew.recommendation, term.recommendation, ri.recommendation], warnings=warnings,
            surfaces=[s.to_dict() for s in surfaces[:6]], skew=skew.to_dict(), term_structure=term.to_dict(), iv_rank_detail=iv_rank.to_dict(), realized_implied=ri.to_dict(),
            diagnostics={"variance_risk_premium": vrp, "vol_crush": crush, "expected_move": em},
        )

    def _maybe_block(self, instrument: str, spot: float, reason: str, warnings: List[str]) -> VolatilityIntelligenceSnapshot:
        if self.fail_closed:
            return VolatilityIntelligenceSnapshot.blocked(instrument, spot, reason, warnings)
        out = VolatilityIntelligenceSnapshot.blocked(instrument, spot, reason, warnings)
        return VolatilityIntelligenceSnapshot(**{**out.to_dict(), "approved": True, "status": "DEGRADED", "severity": "WARNING", "primary_reason": reason, "reasons": [reason]})

    @staticmethod
    def _surface_anomaly_score(surface) -> float:
        pts = surface.surface_points or []
        ivs = [float(p.get("iv") or 0.0) for p in pts if float(p.get("iv") or 0.0) > 0]
        if len(ivs) < 4:
            return 75.0
        span = max(ivs) - min(ivs)
        score = min(100.0, span * 250.0)
        if surface.quality_score < 45:
            score += 20.0
        return round(max(0.0, min(100.0, score)), 2)

    @staticmethod
    def _strategy_recommendation(regime: Dict[str, Any], skew, term, crush, ri) -> str:
        if term.term_state == "FRONT_IV_INVERSION" or crush["vol_crush_risk"] == "EXTREME":
            return "AVOID_NAKED_BUYING_USE_DEFINED_RISK_OR_WAIT"
        if regime["vol_regime"] == "HIGH_IV_REGIME" and ri.state == "IMPLIED_RICH_VS_REALIZED":
            return "DEFINED_RISK_PREMIUM_SELLING_PREFERRED_IF_RANGE_CONFIRMED"
        if regime["vol_regime"] in {"LOW_IV_REGIME", "REALIZED_EXPANSION_PRESSURE"}:
            return "DEBIT_SPREAD_OR_BACKSPREAD_IF_BREAKOUT_CONFIRMED"
        if skew.skew_state == "STEEP_PUT_SKEW":
            return "AVOID_EXPENSIVE_PUTS_CONSIDER_PUT_CREDIT_DEFINED_RISK"
        return "VOL_NEUTRAL_USE_REGIME_AND_EV_GATE"
