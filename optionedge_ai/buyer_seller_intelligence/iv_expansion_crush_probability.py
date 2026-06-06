from __future__ import annotations
from dataclasses import dataclass

@dataclass
class IVExpansionCrushProbability:
    expansion_probability: float
    crush_probability: float
    favored_side: str

class IVExpansionCrushModel:
    def estimate(self, iv_rank: float, iv_percentile: float, expected_move_pct: float, event_score: float) -> IVExpansionCrushProbability:
        expansion = 35 + max(0, 55-iv_rank)*0.35 + max(0, event_score-55)*0.45 + max(0, expected_move_pct-1.0)*4
        crush = 35 + max(0, iv_rank-55)*0.40 + max(0, iv_percentile-60)*0.35 - max(0, event_score-70)*0.20
        expansion=max(0,min(100,expansion)); crush=max(0,min(100,crush))
        side='BUYERS' if expansion-crush>8 else 'SELLERS' if crush-expansion>8 else 'BALANCED'
        return IVExpansionCrushProbability(round(expansion,2), round(crush,2), side)
