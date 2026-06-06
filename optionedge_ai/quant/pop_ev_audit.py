from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List


@dataclass(frozen=True)
class PopEvAuditResult:
    status: str
    approved: bool
    severity: str
    primary_reason: str
    reasons: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    next_action: str = ""
    diagnostics: dict[str, Any] = field(default_factory=dict)


class PopEvReliabilityAuditor:
    """Audits POP/EV before the numbers are trusted as final rejection truth."""

    def audit(self, rr: Any, *, chain: Any = None, strike: Any = None, strategy: str = "", instrument: str = "") -> PopEvAuditResult:
        reasons: list[str] = []
        warnings: list[str] = []
        diagnostics: dict[str, Any] = {"instrument": instrument, "strategy": strategy}

        if rr is None:
            return PopEvAuditResult("BLOCKED", False, "FATAL", "RR_RESULT_MISSING", ["RR_RESULT_MISSING"], next_action="Wait for risk/reward calculation to complete before judging the setup.", diagnostics=diagnostics)

        pop = self._num(getattr(rr, "probability_of_profit", None), None)
        ev = self._num(getattr(rr, "net_expected_value", getattr(rr, "expected_value", None)), None)
        max_loss = self._num(getattr(rr, "max_loss", None), None)
        max_profit = self._num(getattr(rr, "max_profit", None), None)
        quality = self._num(getattr(rr, "distribution_quality", None), None)
        scenario = getattr(rr, "scenario_report", None) or {}
        diagnostics.update({"pop": pop, "net_ev": ev, "max_loss": max_loss, "max_profit": max_profit, "distribution_quality": quality})

        if pop is None:
            reasons.append("POP_MISSING")
        elif pop <= 0.0:
            diag = scenario.get("diagnostics", {}) if isinstance(scenario, dict) else {}
            # POP=0 can be valid only if the distribution quality is strong and payoffs prove no profitable region.
            if quality is None or quality < 45.0 or not diag:
                reasons.append("POP_ZERO_REQUIRES_DATA_AUDIT")
            else:
                warnings.append("POP_ZERO_CONFIRMED_BY_SCENARIO_MODEL")

        if ev is None:
            reasons.append("EV_MISSING")
        elif ev < 0:
            warnings.append("NEGATIVE_EV_AFTER_COSTS")
            if max_loss is not None and abs(ev) > max(500.0, abs(max_loss) * 0.35):
                warnings.append("NEGATIVE_EV_MATERIAL_VS_MAX_LOSS")

        if max_profit is not None and max_loss is not None and max_profit <= 0 and max_loss <= 0:
            reasons.append("INVALID_PAYOFF_BOUNDS")

        if quality is not None and quality < 45.0:
            reasons.append("LOW_SCENARIO_DISTRIBUTION_QUALITY")

        status = "APPROVED" if not reasons else "BLOCKED"
        primary = (reasons or warnings or ["POP_EV_AUDIT_OK"])[0]
        next_action = self._next_action(primary)
        return PopEvAuditResult(status, not reasons, "WARNING" if reasons else "INFO", primary, sorted(set(reasons)), sorted(set(warnings)), next_action, diagnostics)

    def _next_action(self, primary: str) -> str:
        mapping = {
            "POP_ZERO_REQUIRES_DATA_AUDIT": "Do not silently reject as LOW_POP. Verify option-chain freshness, IV/Greeks, scenario distribution quality, and selected legs before trusting POP=0.",
            "POP_MISSING": "Wait for a valid POP calculation. Treat the setup as watch-only, not executable.",
            "EV_MISSING": "Wait for a valid cost-adjusted expected value calculation before approving or rejecting.",
            "LOW_SCENARIO_DISTRIBUTION_QUALITY": "Wait for better market data quality or stronger scenario distribution before judging POP/EV.",
            "INVALID_PAYOFF_BOUNDS": "Reject and repair strategy leg construction because payoff bounds are invalid.",
            "NEGATIVE_EV_AFTER_COSTS": "Keep on watch; execute only if spread pricing, premium quality, and slippage-adjusted EV improve.",
        }
        return mapping.get(primary, "POP/EV calculation is reliable enough for the decision gate.")

    def _num(self, value: Any, default: Any = 0.0) -> Any:
        try:
            if value is None or value == "":
                return default
            return float(value)
        except Exception:
            return default
