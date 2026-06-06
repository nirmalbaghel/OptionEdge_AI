from __future__ import annotations

from typing import Iterable, List

from .models import IntelligenceCheck
from .utils import unique_reasons


class NoTradeFilter:
    """Converts soft warnings into final NO_TRADE / WAIT / REJECT when required."""

    HARD_KEYWORDS = (
        "BLOCK_NO_TRADE", "MTF", "conflicts", "blocked", "too weak", "too wide", "liquidity", "score", "Risk/reward", "RR too low",
    )

    def evaluate(self, checks: Iterable[IntelligenceCheck]) -> IntelligenceCheck:
        checks = list(checks or [])
        hard: List[str] = []
        warnings: List[str] = []
        for chk in checks:
            if not chk.approved or chk.action in {"REJECT", "NO_TRADE"}:
                hard.extend(chk.reasons)
            elif chk.action == "WAIT":
                warnings.extend(chk.warnings or chk.reasons)
            warnings.extend(chk.warnings)
        hard = unique_reasons(hard)
        warnings = unique_reasons(warnings)
        if hard:
            return IntelligenceCheck("no_trade_filter", False, "NO_TRADE", 0.0, "BLOCK", hard, warnings, {"hard_blocks": len(hard), "warnings": len(warnings)})
        if warnings:
            return IntelligenceCheck("no_trade_filter", True, "WAIT", 72.0, "WARN", ["No hard block, but wait conditions are active"], warnings, {"hard_blocks": 0, "warnings": len(warnings)})
        return IntelligenceCheck("no_trade_filter", True, "ALLOW", 100.0, "INFO", ["No-trade filter passed"], [], {"hard_blocks": 0, "warnings": 0})
