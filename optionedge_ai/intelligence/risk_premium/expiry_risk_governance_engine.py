from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from ._utils import clamp, days_to_expiry, first, sf, to_dict, upper


@dataclass
class ExpiryRiskResult:
    expiry_risk_status: str = "UNKNOWN"
    same_day_expiry_risk: str = "UNKNOWN"
    near_expiry_theta_gamma_risk: str = "UNKNOWN"
    expiry_adjustment_risk: str = "UNKNOWN"
    max_pain_context: str = "UNPUBLISHED"
    expiry_decision_impact: str = "NEUTRAL"
    expiry_risk_explanation: list[str] = field(default_factory=list)
    confidence: float = 0.0
    data_quality: str = "UNKNOWN"
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ExpiryRiskGovernanceEngine:
    """Expiry risk gate using only published expiry/premium/OI truth."""

    def __init__(self, *, same_day_expiry_debit_block: bool = True, near_expiry_hours: float = 8.0, high_gamma_theta_risk_threshold: float = 70.0, use_max_pain_only_if_published: bool = True, expiry_risk_block_threshold: float = 74.0, expiry_risk_wait_threshold: float = 52.0) -> None:
        self.same_day_block = bool(same_day_expiry_debit_block)
        self.near_expiry_hours = float(near_expiry_hours)
        self.high_gamma_theta = float(high_gamma_theta_risk_threshold)
        self.use_max_pain_only_if_published = bool(use_max_pain_only_if_published)
        self.block_threshold = float(expiry_risk_block_threshold)
        self.wait_threshold = float(expiry_risk_wait_threshold)

    def evaluate(self, *, expiry_context: Any = None, premium: Any = None, oi_flow: Any = None, strategy_name: str | None = None) -> ExpiryRiskResult:
        e = to_dict(expiry_context); p = to_dict(premium); o = to_dict(oi_flow)
        reasons: list[str] = []; warnings: list[str] = []
        risk = 0.0
        strategy = (strategy_name or str(first(e, p, names=("strategy", "strategy_name"), default=""))).lower()
        debit_like = any(x in strategy for x in ("debit", "long", "bull_call", "bear_put", "call", "put")) and not any(x in strategy for x in ("credit", "short", "condor"))
        expiry = first(e, p, names=("expiry", "selected_expiry", "contract_expiry"), default="")
        dte = first(e, p, names=("days_to_expiry", "dte"), default=None)
        dte = int(sf(dte, -999)) if dte not in (None, "") else days_to_expiry(expiry)
        if dte == -999:
            dte = None
        hours_to_expiry = sf(first(e, p, names=("hours_to_expiry",), default=-1), -1)
        theta_score = sf(first(e, p, names=("theta_gamma_risk_score", "theta_decay_score", "gamma_risk_score"), default=-1), -1)
        movement_potential = sf(first(e, p, names=("movement_potential", "expected_move", "target_move"), default=-1), -1)
        premium_paid = sf(first(e, p, names=("premium", "net_debit", "spread_debit", "entry_premium"), default=-1), -1)
        exp_adj = upper(first(o, e, names=("expiry_adjustment_risk",), default="UNKNOWN"), "UNKNOWN")
        same_day = dte == 0 or (hours_to_expiry >= 0 and hours_to_expiry <= self.near_expiry_hours)
        same_day_state = "NO"
        if same_day:
            same_day_state = "SAME_DAY_OR_LAST_SESSION"
            risk += 18
            reasons.append("Same-day/last-session expiry risk is active")
            weak_move = movement_potential > 0 and premium_paid > 0 and premium_paid / movement_potential > 0.35
            if self.same_day_block and debit_like and (weak_move or upper(first(p, names=("premium_decay_risk", "theta_decay_risk"), default="")) in {"HIGH", "EXTREME"}):
                risk += 56
                reasons.append("Same-day debit option/spread blocked or size-reduced because movement potential is weak versus premium decay")
        near_state = "LOW"
        if dte is not None and 0 <= dte <= 1:
            near_state = "HIGH"
            risk += 14
        if theta_score >= self.high_gamma_theta:
            near_state = "HIGH"
            risk += 22
            reasons.append("Near-expiry theta/gamma risk is high")
        elif theta_score >= self.high_gamma_theta * 0.75:
            near_state = "MEDIUM" if near_state == "LOW" else near_state
            risk += 8
        if exp_adj in {"HIGH", "EXPIRY_ADJUSTMENT_RISK", "YES"}:
            risk += 26
            reasons.append("OI flow indicates expiry adjustment risk")
        max_pain = first(e, p, names=("max_pain", "max_pain_level"), default=None)
        max_pain_ctx = "UNPUBLISHED"
        if max_pain not in (None, "", "UNKNOWN"):
            spot = sf(first(e, p, names=("spot", "underlying_price", "current_price"), default=0), 0)
            dist = abs(spot - sf(max_pain)) if spot else 0.0
            max_pain_ctx = f"PUBLISHED_MAX_PAIN:{max_pain};DISTANCE:{round(dist, 2)}"
            warnings.append("Max pain is used only as expiry context, not an entry signal")
        elif self.use_max_pain_only_if_published:
            max_pain_ctx = "UNPUBLISHED_NOT_USED"
        if expiry in (None, "") and dte is None:
            warnings.append("Expiry truth missing; expiry risk cannot be fully scored")
            risk += 10
        risk = clamp(risk)
        if risk >= self.block_threshold:
            status = "EXPIRY_RISK_BLOCK"; impact = "BLOCK"
        elif risk >= self.wait_threshold:
            status = "EXPIRY_RISK_WAIT"; impact = "WAIT"
        elif risk >= 35:
            status = "EXPIRY_RISK_REDUCE"; impact = "REDUCE"
        else:
            status = "ACCEPTABLE"; impact = "NEUTRAL"
        dq = "PARTIAL" if warnings and (expiry in (None, "") and dte is None) else "OK"
        return ExpiryRiskResult(status, same_day_state, near_state, exp_adj, max_pain_ctx, impact, reasons or ["Expiry risk accepted with available truth inputs"], round(100-risk,2), dq, warnings)
