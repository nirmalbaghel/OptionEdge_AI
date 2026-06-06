from __future__ import annotations
from dataclasses import dataclass, field
from typing import List

@dataclass
class ThetaGammaEdge:
    theta_edge_score: float
    gamma_edge_score: float
    favors: str
    reasons: List[str] = field(default_factory=list)

class ThetaGammaEdgeModel:
    def score(self, volatility_state: str, days_to_expiry: float, gamma_pressure: float = 0.0) -> ThetaGammaEdge:
        theta = 50.0; gamma = 50.0; reasons=[]
        if days_to_expiry <= 2:
            theta += 18; gamma += 15; reasons.append('Near expiry increases theta and gamma sensitivity')
        if volatility_state in {'FAVOR_SELLING','HIGH_IV'}:
            theta += 12; reasons.append('High IV supports theta harvesting')
        if volatility_state in {'FAVOR_BUYING','IV_EXPANSION'}:
            gamma += 14; reasons.append('IV expansion supports long gamma')
        if abs(gamma_pressure) > 1_000_000:
            gamma += 8; theta -= 6; reasons.append('Large gamma pressure raises short-gamma risk')
        theta=max(0,min(100,theta)); gamma=max(0,min(100,gamma))
        favors='SELLERS' if theta-gamma>10 else 'BUYERS' if gamma-theta>10 else 'BALANCED'
        return ThetaGammaEdge(theta, gamma, favors, reasons)
