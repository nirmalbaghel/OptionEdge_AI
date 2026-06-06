from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from ._utils import first, sf, to_dict, upper


@dataclass
class SpreadValueExitGovernanceResult:
    spread_value_health: str = "UNKNOWN"
    spread_collapse_pct: float = 0.0
    hard_spread_sl_status: str = "UNKNOWN"
    stale_price_exit_block: str = "UNKNOWN"
    broker_truth_exit_precedence: str = "ENFORCED"
    protection_truth_status: str = "UNKNOWN"
    exit_escalation_reason: str = ""
    exit_decision_impact: str = "NEUTRAL"
    data_quality: str = "UNKNOWN"
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class SpreadValueExitGovernanceEngine:
    """Open-position spread-value exit governance. No broker calls; consumes published truth only."""

    def __init__(self, *, spread_collapse_hard_exit_pct: float = 80.0, spread_collapse_warning_pct: float = 40.0, require_fill_verified: bool = True, require_protection_verified: bool = True, stale_price_blocks_exit_optimism: bool = True, max_hold_without_reason_seconds: int = 60) -> None:
        self.hard_pct = float(spread_collapse_hard_exit_pct)
        self.warn_pct = float(spread_collapse_warning_pct)
        self.require_fill = bool(require_fill_verified)
        self.require_protection = bool(require_protection_verified)
        self.stale_blocks = bool(stale_price_blocks_exit_optimism)
        self.max_hold_without_reason_seconds = int(max_hold_without_reason_seconds)

    def evaluate(self, *, position: Any = None, spread_truth: Any = None, adverse_context: Any = None) -> SpreadValueExitGovernanceResult:
        p = to_dict(position); s = to_dict(spread_truth); a = to_dict(adverse_context)
        warnings: list[str] = []
        entry = sf(first(s, p, names=("entry_spread_value", "entry_price", "entry_debit", "avg_entry"), default=0), 0)
        current = sf(first(s, p, names=("current_spread_value", "current_price", "current_debit", "ltp"), default=0), 0)
        explicit_collapse = sf(first(s, p, names=("spread_collapse_pct", "collapse_pct", "loss_pct"), default=-1), -1)
        collapse = explicit_collapse if explicit_collapse >= 0 else (max(0.0, (entry-current)/entry*100.0) if entry > 0 and current >= 0 else 0.0)
        price_status = upper(first(s, p, names=("price_status", "pnl_reliability", "quote_status"), default="OK"), "OK")
        fill = upper(first(s, p, names=("fill_verified", "fill_verification_status"), default="UNKNOWN"), "UNKNOWN")
        protection = upper(first(s, p, names=("protection_verified", "protection_status", "sl_verified"), default="UNKNOWN"), "UNKNOWN")
        health = "HEALTHY"; hard_sl = "NOT_HIT"; impact = "NEUTRAL"; reason = ""
        stale_block = "NO"
        if self.stale_blocks and any(x in price_status for x in ("STALE", "WARNING", "UNSAFE", "UNKNOWN")):
            stale_block = "YES"; impact = "EXIT_ESCALATE"; health = "UNSAFE_STALE_PRICE"; reason = "Stale/unsafe price blocks optimistic HOLD"; warnings.append("STALE_PRICE_BLOCKS_EXIT_OPTIMISM")
        if self.require_fill and fill in {"NO", "FALSE", "UNVERIFIED", "FAILED", "UNKNOWN"}:
            impact = "EXIT_ESCALATE"; health = "UNSAFE_FILL_UNVERIFIED"; reason = "Fill verification is not confirmed; HOLD cannot rely on signal optimism"; warnings.append("FILL_VERIFICATION_REQUIRED")
        if self.require_protection and protection in {"NO", "FALSE", "MISSING", "UNVERIFIED", "FAILED", "UNKNOWN"}:
            impact = "EXIT_ESCALATE"; health = "UNSAFE_PROTECTION_MISSING"; reason = "Protection/SL verification is missing; broker truth has precedence"; warnings.append("PROTECTION_VERIFICATION_REQUIRED")
        if collapse >= self.hard_pct:
            health = "CRITICAL_COLLAPSE"; hard_sl = "HIT"; impact = "EXIT_ESCALATE"; reason = f"Spread value collapsed {round(collapse,2)}%; HOLD is not allowed"
        elif collapse >= self.warn_pct and impact == "NEUTRAL":
            health = "COLLAPSE_WARNING"; hard_sl = "WARNING"; impact = "WAIT"; reason = f"Spread value collapsed {round(collapse,2)}%; tighten exit"
        if not reason and upper(a.get("adverse_context_status")) in {"HIGH", "ADVERSE"}:
            impact = "WAIT"; reason = str(a.get("exit_escalation_reason") or "Adverse zone/OI/context requires exit tightening")
        dq = "INSUFFICIENT" if entry <= 0 and current <= 0 and explicit_collapse < 0 else "OK"
        if dq == "INSUFFICIENT":
            warnings.append("SPREAD_VALUE_TRUTH_MISSING")
            if impact == "NEUTRAL": impact = "WAIT"
            if not reason: reason = "Spread value truth missing; HOLD must be explained by broker/exit truth"
            health = "UNKNOWN_SPREAD_VALUE"
        return SpreadValueExitGovernanceResult(health, round(collapse,2), hard_sl, stale_block, "BROKER_FILL_PROTECTION_STALE_PRICE_PRECEDENCE", protection, reason, impact, dq, warnings)
