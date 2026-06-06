from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from ._utils import first, sf, to_dict, upper


@dataclass
class StrategyRiskGovernanceResult:
    strategy_risk_governance_status: str = "UNKNOWN"
    short_premium_restriction: str = "UNKNOWN"
    broker_margin_truth_status: str = "UNKNOWN"
    max_loss_truth_status: str = "UNKNOWN"
    small_capital_guard_status: str = "UNKNOWN"
    strategy_risk_decision_impact: str = "NEUTRAL"
    strategy_risk_explanation: list[str] = field(default_factory=list)
    data_quality: str = "UNKNOWN"
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class StrategyRiskGovernanceEngine:
    """Strategy-level risk governance handoff. It reuses existing risk truth fields instead of replacing risk engines."""

    SHORT_PREMIUM = ("credit", "short", "condor", "straddle", "strangle", "iron", "calendar")

    def __init__(self, *, block_short_premium_on_small_capital: bool = True, require_broker_margin_truth: bool = True, require_max_loss_truth: bool = True, max_risk_to_capital_pct: float = 2.0, block_event_day_short_premium: bool = True) -> None:
        self.block_short_premium_on_small_capital = bool(block_short_premium_on_small_capital)
        self.require_broker_margin_truth = bool(require_broker_margin_truth)
        self.require_max_loss_truth = bool(require_max_loss_truth)
        self.max_risk_to_capital_pct = float(max_risk_to_capital_pct)
        self.block_event_day_short_premium = bool(block_event_day_short_premium)

    def evaluate(self, *, strategy: Any = None, capital: Any = None, risk_truth: Any = None, expiry: Any = None) -> StrategyRiskGovernanceResult:
        s = to_dict(strategy); c = to_dict(capital); r = to_dict(risk_truth); e = to_dict(expiry)
        name = str(first(s, r, names=("strategy", "strategy_name", "name"), default="UNKNOWN")).lower()
        short_premium = any(x in name for x in self.SHORT_PREMIUM)
        reasons: list[str] = []; warnings: list[str] = []; hard = False; wait = False
        capital_amount = sf(first(c, r, names=("capital", "available_capital", "account_capital", "daily_capital"), default=0), 0)
        max_loss = sf(first(s, r, names=("max_loss", "worst_case_loss", "defined_max_loss"), default=-1), -1)
        margin = sf(first(s, r, names=("broker_margin", "required_margin", "margin_required"), default=-1), -1)
        margin_status = upper(first(s, r, names=("broker_margin_truth_status", "margin_status"), default="UNKNOWN"), "UNKNOWN")
        max_loss_status = upper(first(s, r, names=("max_loss_truth_status",), default="UNKNOWN"), "UNKNOWN")
        small_capital = bool(first(c, r, names=("small_capital_mode", "is_small_capital"), default=False)) or (capital_amount > 0 and capital_amount <= 250000)
        risk_pct = (max_loss / capital_amount * 100.0) if max_loss >= 0 and capital_amount > 0 else None
        short_restriction = "NOT_SHORT_PREMIUM"
        if short_premium:
            short_restriction = "SHORT_PREMIUM_REVIEW_REQUIRED"
            if small_capital and self.block_short_premium_on_small_capital:
                hard = True; reasons.append("Short-premium/range strategy is blocked under small-capital governance unless separately approved")
            if self.block_event_day_short_premium and upper(first(e, names=("event_day", "event_risk"), default="NO")) in {"YES", "HIGH", "EVENT"}:
                hard = True; reasons.append("Short-premium strategy blocked on event-risk day")
        if self.require_broker_margin_truth and short_premium:
            if margin < 0 and margin_status not in {"OK", "VERIFIED"}:
                hard = True; reasons.append("Broker margin truth is missing for short-premium strategy")
            elif margin_status in {"UNKNOWN", "MISSING", "UNVERIFIED"}:
                hard = True; reasons.append("Broker margin truth is not verified")
        if self.require_max_loss_truth:
            if max_loss < 0 and max_loss_status not in {"OK", "VERIFIED"}:
                wait = True; warnings.append("Max-loss truth is missing; reduce/wait unless existing defined-risk engine verifies it")
            elif max_loss_status in {"UNKNOWN", "MISSING", "UNVERIFIED"}:
                wait = True; warnings.append("Max-loss truth is not verified")
        if risk_pct is not None and risk_pct > self.max_risk_to_capital_pct:
            hard = True; reasons.append(f"Risk-to-capital {round(risk_pct,2)}% exceeds configured limit {self.max_risk_to_capital_pct}%")
        if hard:
            status = "STRATEGY_RISK_BLOCK"; impact = "BLOCK"
        elif wait:
            status = "STRATEGY_RISK_WAIT"; impact = "WAIT"
        else:
            status = "ACCEPTABLE"; impact = "NEUTRAL"
        dq = "PARTIAL" if warnings else "OK"
        return StrategyRiskGovernanceResult(status, short_restriction, margin_status if margin_status != "UNKNOWN" else ("VERIFIED" if margin >= 0 else "MISSING"), max_loss_status if max_loss_status != "UNKNOWN" else ("VERIFIED" if max_loss >= 0 else "MISSING"), "SMALL_CAPITAL" if small_capital else "NORMAL", impact, reasons or ["Strategy risk governance accepted with available truth inputs"], dq, warnings)
