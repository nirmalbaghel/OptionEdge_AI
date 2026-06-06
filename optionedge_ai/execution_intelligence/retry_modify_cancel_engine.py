from __future__ import annotations
from dataclasses import dataclass, asdict
from typing import Any, Dict, List


@dataclass(frozen=True)
class RetryPlan:
    retry_budget: int
    cancel_before_retry: bool
    escalation: str
    max_slippage_pct: float

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class RetryModifyCancelEngine:
    def plan(self, retry_budget: int = 2, max_slippage_pct: float = 1.5) -> RetryPlan:
        return RetryPlan(max(0, int(retry_budget)), True, "PASSIVE_TO_MID_TO_AGGRESSIVE_LIMIT", float(max_slippage_pct))
