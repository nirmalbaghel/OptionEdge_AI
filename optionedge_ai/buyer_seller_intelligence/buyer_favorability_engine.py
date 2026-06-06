from __future__ import annotations
from dataclasses import dataclass, field
from typing import List

@dataclass
class BuyerFavorability:
    score: float
    approved: bool
    reasons: List[str] = field(default_factory=list)

class BuyerFavorabilityEngine:
    def score(self, chart_score: float, iv_expansion_prob: float, order_flow_score: float, rr: float = 1.5) -> BuyerFavorability:
        s = chart_score*.35 + iv_expansion_prob*.30 + order_flow_score*.25 + min(100, rr*35)*.10
        reasons=[f'Chart={chart_score:.1f}', f'IV expansion={iv_expansion_prob:.1f}', f'Order flow={order_flow_score:.1f}', f'RR={rr:.2f}']
        return BuyerFavorability(round(s,2), s>=58, reasons)
