
from __future__ import annotations
from typing import Any, Dict, Iterable, List, Optional

from optionedge_ai.contracts.models import OptionChainSnapshot, StrategyCandidate, StrategyProfile, StrikeSelectionResult
from .base_strategy import StrategyEvaluation, StrategyLegToolkit
from .bull_call_spread_engine import BullCallSpreadEngine
from .bear_put_spread_engine import BearPutSpreadEngine
from .bull_put_spread_engine import BullPutSpreadEngine
from .bear_call_spread_engine import BearCallSpreadEngine
from .iron_condor_engine import IronCondorEngine
from .iron_fly_engine import IronFlyEngine
from .calendar_spread_engine import CalendarSpreadEngine
from .diagonal_spread_engine import DiagonalSpreadEngine
from .ratio_spread_engine import RatioSpreadEngine
from .backspread_engine import BackspreadEngine
from .straddle_engine import ShortStraddleEngine
from .strangle_engine import ShortStrangleEngine
from .long_straddle_engine import LongStraddleEngine
from .long_strangle_engine import LongStrangleEngine
from .synthetic_future_engine import SyntheticFutureEngine
from .expiry_pinning_engine import ExpiryPinningEngine
from .vrp_harvesting_engine import VrpHarvestingEngine
from .oi_shift_breakout_engine import OiShiftBreakoutEngine
from .iv_expansion_breakout_engine import IvExpansionBreakoutEngine
from .gamma_scalping_engine import GammaScalpingEngine
from .debit_spread_momentum_engine import DebitSpreadMomentumEngine


class StrategyFactoryEngine:
    """Strategy Factory 2.0 orchestration layer.

    Converts the old strategy-name list into strategy-specific engines with
    explicit regime/vol/skew/expiry/risk/liquidity/repair rules. The factory is
    intentionally a common gate for PAPER and LIVE; execution mode differences
    remain downstream in the existing execution layer.
    """

    def __init__(self, settings: Any = None) -> None:
        self.settings = settings
        self.toolkit = StrategyLegToolkit(
            self._get_float("greeks.risk_free_rate", 0.065),
            self._get_float("greeks.fallback_iv", 0.18),
        )
        classes = [
            BullCallSpreadEngine, BearPutSpreadEngine, BullPutSpreadEngine, BearCallSpreadEngine,
            IronCondorEngine, IronFlyEngine, CalendarSpreadEngine, DiagonalSpreadEngine,
            RatioSpreadEngine, BackspreadEngine, ShortStraddleEngine, ShortStrangleEngine,
            LongStraddleEngine, LongStrangleEngine, SyntheticFutureEngine, ExpiryPinningEngine,
            VrpHarvestingEngine, OiShiftBreakoutEngine, IvExpansionBreakoutEngine,
            GammaScalpingEngine, DebitSpreadMomentumEngine,
        ]
        self._engines = {c(self.toolkit).name: c(self.toolkit) for c in classes}
        self.enabled = self._get_bool("strategy_factory.enabled", True)
        self.fail_closed = self._get_bool("strategy_factory.fail_closed", True)
        self.min_engine_score = self._get_float("strategy_factory.min_engine_score", 62.0)
        self.live_requires_dedicated_engine = self._get_bool("strategy_factory.live_requires_dedicated_engine", True)

    def _get(self, key: str, default: Any = None) -> Any:
        if self.settings is None:
            return default
        if hasattr(self.settings, "get"):
            try:
                return self.settings.get(key, default)
            except Exception:
                return default
        return default

    def _get_bool(self, key: str, default: bool) -> bool:
        return bool(self._get(key, default))

    def _get_float(self, key: str, default: float) -> float:
        try:
            return float(self._get(key, default))
        except Exception:
            return default

    def engine_for(self, strategy_name: str):
        return self._engines.get(str(strategy_name or ""))

    def strategy_names(self) -> List[str]:
        return sorted(self._engines)

    def apply_governance(self, candidates: List[StrategyCandidate], *, regime: Any, chain: OptionChainSnapshot, volatility_report: Any = None, chart: Any = None, prediction: Dict[str, Any] | None = None, mode: str = "PAPER") -> List[StrategyCandidate]:
        if not self.enabled:
            return candidates
        evaluated: List[StrategyCandidate] = []
        for c in candidates:
            ev = self.evaluate_candidate(c.profile, regime=regime, chain=chain, volatility_report=volatility_report, chart=chart, prediction=prediction, mode=mode)
            self._attach_to_candidate(c, ev)
            if not ev.approved and self.fail_closed and str(mode).upper() in {"LIVE", "RESTRICTED", "PAPER"}:
                c.eligibility_status = "REJECTED_BEFORE_SCORING"
                c.rejection_stage = "STRATEGY_FACTORY_2_0"
                c.primary_reject_reason = (ev.blockers or ev.warnings or ["STRATEGY_ENGINE_NOT_APPROVED"])[0]
                c.secondary_reject_reasons = sorted(set(c.secondary_reject_reasons + ev.blockers + ev.warnings))
                c.human_explanation = f"Strategy Factory 2.0 blocked {c.profile.name}: {c.primary_reject_reason}"
            else:
                if ev.approved:
                    c.score += min(10.0, max(0.0, (ev.score - 60.0) * 0.12))
                    c.reasons.append(f"Strategy Factory approved: {ev.score:.1f}")
                else:
                    c.penalties.extend(ev.warnings[:3])
                    c.score -= min(12.0, max(0.0, 65.0 - ev.score) * 0.2)
            evaluated.append(c)
        return sorted(evaluated, key=lambda x: float(getattr(x, "score", 0.0)), reverse=True)

    def evaluate_candidate(self, profile: StrategyProfile, *, regime: Any, chain: OptionChainSnapshot, volatility_report: Any = None, chart: Any = None, prediction: Dict[str, Any] | None = None, mode: str = "PAPER") -> StrategyEvaluation:
        engine = self.engine_for(profile.name)
        if not engine:
            approved = not (self.live_requires_dedicated_engine and str(mode).upper() in {"PAPER", "LIVE", "RESTRICTED"})
            return StrategyEvaluation(profile.name, approved, 0.0 if not approved else 50.0, "NO_DEDICATED_ENGINE", "REJECT_STRATEGY_ENGINE" if not approved else "ALLOW_LEGACY_ENGINE", blockers=["No dedicated strategy engine registered"], risk_model="LEGACY")
        ev = engine.evaluate(profile=profile, chain=chain, regime=regime, volatility_report=volatility_report, chart=chart, prediction=prediction)
        if ev.score < self.min_engine_score:
            ev.approved = False
            ev.status = "ENGINE_SCORE_BELOW_THRESHOLD"
            ev.action = "REJECT_STRATEGY_ENGINE"
            ev.blockers.append(f"Strategy engine score {ev.score:.1f} below required {self.min_engine_score:.1f}")
        return ev

    def build_structure(self, profile: StrategyProfile, chain: OptionChainSnapshot, lot_size: int, *, evaluation: StrategyEvaluation | None = None) -> Optional[StrikeSelectionResult]:
        engine = self.engine_for(profile.name)
        if not engine:
            return None
        return engine.to_strike_selection_result(chain, int(lot_size), evaluation=evaluation)

    def _attach_to_candidate(self, candidate: StrategyCandidate, ev: StrategyEvaluation) -> None:
        candidate.score_breakdown["strategy_factory_score"] = round(ev.score, 2)
        candidate.score_breakdown["strategy_factory_status"] = ev.status
        candidate.score_breakdown["strategy_factory_action"] = ev.action
        candidate.score_breakdown["strategy_factory_structure"] = ev.dashboard_row.get("structure_type", "")
        candidate.score_breakdown["strategy_factory_risk_model"] = ev.risk_model
        candidate.score_breakdown["strategy_factory_repair_rule"] = ev.repair_rule
        if ev.reasons:
            candidate.reasons.extend(["Strategy Factory: " + r for r in ev.reasons[:3]])
        if ev.warnings:
            candidate.penalties.extend(["Strategy Factory warning: " + w for w in ev.warnings[:3]])
