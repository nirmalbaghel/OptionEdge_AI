from __future__ import annotations
from dataclasses import dataclass
from typing import Any, Dict, List
from optionedge_ai.contracts.enums import TradingMode

@dataclass(frozen=True)
class ExecutionModePolicyResult:
    requested_mode: str
    effective_mode: str
    approved: bool
    reasons: List[str]
    metadata: Dict[str, object]

class ExecutionModePolicy:
    """Keeps PAPER/LIVE decisions identical and isolates mode changes to adapters."""
    def __init__(self, settings: Any):
        self.settings = settings
    def resolve(self, requested_mode: str) -> ExecutionModePolicyResult:
        mode = requested_mode.upper()
        reasons: List[str] = []
        allowed = {m.value for m in TradingMode}
        if mode not in allowed:
            reasons.append(f"INVALID_MODE_{mode}")
            mode = TradingMode.PAPER.value
        if mode == TradingMode.LIVE.value and not bool(self.settings.get("execution.allow_real_orders", False)):
            reasons.append("LIVE_REQUESTED_BUT_ALLOW_REAL_ORDERS_FALSE")
            mode = TradingMode.RESTRICTED.value if bool(self.settings.get("restricted_live.enabled", True)) else TradingMode.PAPER.value
        return ExecutionModePolicyResult(requested_mode, mode, not reasons, reasons, {"same_logic_across_modes": self.settings.get("decision_policy.same_logic_across_modes", True)})
