from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Dict, List
from .theta_gamma_edge_model import ThetaGammaEdgeModel
from .iv_expansion_crush_probability import IVExpansionCrushModel
from .buyer_favorability_engine import BuyerFavorabilityEngine
from .seller_favorability_engine import SellerFavorabilityEngine

@dataclass
class BuyerSellerSnapshot:
    buyer_score: float
    seller_score: float
    favored_side: str
    iv_expansion_probability: float
    iv_crush_probability: float
    theta_edge_score: float
    gamma_edge_score: float
    reasons: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

class BuyerSellerDecisionEngine:
    def __init__(self):
        self.theta_gamma = ThetaGammaEdgeModel(); self.iv = IVExpansionCrushModel(); self.buyer = BuyerFavorabilityEngine(); self.seller = SellerFavorabilityEngine()
    def snapshot(self, vol, chart, order_flow, chain, news, rr: float = 1.5) -> BuyerSellerSnapshot:
        chain_intel = chain.metadata.get('chain_intelligence') if isinstance(chain.metadata, dict) else None
        gamma = float(getattr(chain_intel, 'dealer_gamma_exposure', 0) or 0)
        tg = self.theta_gamma.score(vol.volatility_state, chain.metadata.get('days_to_expiry', 3.0), gamma)
        ivp = self.iv.estimate(vol.iv_rank, vol.iv_percentile, vol.expected_move_pct, news.event_score)
        buyer = self.buyer.score(chart.chart_score if chart else 50, ivp.expansion_probability, order_flow.score if order_flow else 50, rr)
        compression = getattr(chain_intel, 'compression_expansion_state', '') == 'COMPRESSION'
        seller = self.seller.score(tg.theta_edge_score, ivp.crush_probability, compression, news.high_impact_nearby)
        side = 'BUYERS' if buyer.score-seller.score>8 else 'SELLERS' if seller.score-buyer.score>8 else 'BALANCED'
        return BuyerSellerSnapshot(buyer.score, seller.score, side, ivp.expansion_probability, ivp.crush_probability, tg.theta_edge_score, tg.gamma_edge_score, buyer.reasons + seller.reasons + tg.reasons, {'buyer': buyer.__dict__, 'seller': seller.__dict__, 'theta_gamma': tg.__dict__, 'iv': ivp.__dict__})
