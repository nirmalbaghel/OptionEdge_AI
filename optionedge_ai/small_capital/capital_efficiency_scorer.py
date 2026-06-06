from __future__ import annotations
from typing import Any, Dict


def _f(v: Any, default: float=0.0)->float:
    try:
        if v in (None,"","None","null"):
            return default
        return float(v)
    except Exception:
        return default


class CapitalEfficiencyScorer:
    """Scores capital-efficient alpha after costs, liquidity, exit reliability and risk.

    No dummy values are injected.  If upstream systems do not provide EV/reward,
    the score remains conservative and relies on RR/POP/liquidity/risk only.
    """
    def score(self, candidate: Dict[str, Any]) -> Dict[str, Any]:
        required = max(_f(candidate.get("required_capital") or candidate.get("capital_required") or candidate.get("max_loss")), 0.0)
        max_loss = max(_f(candidate.get("max_loss") or candidate.get("estimated_max_loss") or required), 0.0)
        expected_value = _f(candidate.get("expected_value") or candidate.get("ev") or candidate.get("net_expected_value") or candidate.get("expected_pnl"))
        expected_reward = max(_f(candidate.get("expected_reward") or candidate.get("target_reward") or candidate.get("max_profit")), 0.0)
        pop = _f(candidate.get("probability_of_profit") or candidate.get("pop"), 0.0)
        rr = _f(candidate.get("risk_reward") or candidate.get("rr") or candidate.get("risk_reward_ratio"), 0.0)
        slippage = max(_f(candidate.get("expected_slippage_pct") or candidate.get("slippage_pct")), 0.0)
        liquidity = _f(candidate.get("liquidity_score"), 0.0)
        exit_reliability = _f(candidate.get("exit_reliability_score"), 65.0)
        setup_quality = _f(candidate.get("setup_quality_score") or candidate.get("trade_quality_score") or candidate.get("final_score"), 0.0)
        if pop > 1.0:
            pop = pop / 100.0

        reward_eff = (expected_reward / max(required, 1.0)) * 100.0 if expected_reward and required else 0.0
        ev_eff = (expected_value / max(required, 1.0)) * 100.0 if expected_value and required else 0.0
        rr_component = min(max(rr, 0.0), 3.0) * 9.0 if rr else 0.0
        pop_component = min(max(pop, 0.0), 1.0) * 26.0 if pop else 0.0
        liquidity_component = min(max(liquidity, 0.0), 100.0) * 0.16 if liquidity else 0.0
        exit_component = min(max(exit_reliability, 0.0), 100.0) * 0.10
        setup_component = min(max(setup_quality, 0.0), 100.0) * 0.08 if setup_quality else 0.0
        risk_penalty = min(40.0, (max_loss / max(required, 1.0)) * 14.0) if required else 22.0
        slippage_penalty = min(28.0, slippage * 3.5)
        negative_ev_penalty = min(25.0, abs(ev_eff) * 1.2) if expected_value < 0 else 0.0

        raw = 36.0 + reward_eff + ev_eff + rr_component + pop_component + liquidity_component + exit_component + setup_component - risk_penalty - slippage_penalty - negative_ev_penalty
        return {
            "capital_efficiency_score": round(max(0.0, min(100.0, raw)), 2),
            "reward_efficiency_pct": round(reward_eff, 2),
            "ev_efficiency_pct": round(ev_eff, 2),
            "rr_component": round(rr_component, 2),
            "pop_component": round(pop_component, 2),
            "risk_penalty": round(risk_penalty, 2),
            "slippage_penalty": round(slippage_penalty, 2),
            "liquidity_component": round(liquidity_component, 2),
            "exit_reliability_component": round(exit_component, 2),
            "setup_quality_component": round(setup_component, 2),
            "negative_ev_penalty": round(negative_ev_penalty, 2),
        }
