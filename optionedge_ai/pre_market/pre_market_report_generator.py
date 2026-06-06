from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List

@dataclass
class PreMarketReport:
    timestamp: datetime
    summary: str
    bias: str
    preferred_strategy_families: List[str]
    blocked_strategy_families: List[str]
    risk_multiplier: float
    checklist: List[str]
    metadata: Dict[str, Any] = field(default_factory=dict)

class PreMarketReportGenerator:
    def generate(self, plan, global_ctx, institutional_ctx) -> PreMarketReport:
        summary = f"Bias={plan.primary_bias}; Global={global_ctx.global_bias}({global_ctx.global_risk_score}); Institutional={institutional_ctx.bias}({institutional_ctx.score})"
        return PreMarketReport(datetime.now(), summary, plan.primary_bias, plan.preferred_strategy_families, plan.blocked_strategy_families, plan.max_risk_multiplier, plan.checklist, {'global': global_ctx.__dict__, 'institutional': institutional_ctx.__dict__, 'plan': plan.__dict__})
