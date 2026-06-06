from __future__ import annotations
from typing import List, Optional
from optionedge_ai.contracts.models import StrategyCandidate

class RiskAdjustedSelector:
    def select(self, candidates: List[StrategyCandidate], min_score: float) -> Optional[StrategyCandidate]:
        for c in candidates:
            if getattr(c, "eligibility_status", "ELIGIBLE") == "REJECTED_BEFORE_SCORING":
                continue
            if c.score >= min_score and not any('blocked' in p.lower() for p in c.penalties):
                return c
        return None
