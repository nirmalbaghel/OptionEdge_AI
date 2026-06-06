from __future__ import annotations
from dataclasses import dataclass, field
from typing import List

@dataclass
class SellerFavorability:
    score: float
    approved: bool
    reasons: List[str] = field(default_factory=list)

class SellerFavorabilityEngine:
    def score(self, theta_score: float, iv_crush_prob: float, chain_compression: bool, event_risk: bool) -> SellerFavorability:
        s = theta_score*.40 + iv_crush_prob*.35 + (65 if chain_compression else 45)*.15 + (20 if event_risk else 70)*.10
        reasons=[f'Theta={theta_score:.1f}', f'IV crush={iv_crush_prob:.1f}', f'Chain compression={chain_compression}', f'Event risk={event_risk}']
        return SellerFavorability(round(s,2), s>=58 and not event_risk, reasons)
