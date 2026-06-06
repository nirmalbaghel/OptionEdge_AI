from __future__ import annotations
from typing import Any, Dict, List
from optionedge_ai.contracts.models import ChainIntelligenceSnapshot
from .oi_velocity_analyzer import OIVelocityAnalyzer
from .option_flow_anomaly_detector import OptionFlowAnomalyDetector
from .chain_depth_analyzer import ChainDepthAnalyzer
from .liquidity_ranker import LiquidityRanker
from .strike_strength_model import StrikeStrengthModel
from .oi_unwinding_classifier import OIUnwindingClassifier
from .dealer_gamma_proxy import DealerGammaProxy
from .expected_move_analyzer import ExpectedMoveAnalyzer
from .chain_compression_detector import ChainCompressionDetector
from .expiry_comparison_engine import ExpiryComparisonEngine

class OptionChainIntelligence:
    """Composite institutional option-chain intelligence layer."""
    def __init__(self):
        self.oi_velocity=OIVelocityAnalyzer(); self.anomaly=OptionFlowAnomalyDetector(); self.depth=ChainDepthAnalyzer(); self.liquidity=LiquidityRanker(); self.strength=StrikeStrengthModel(); self.unwinding=OIUnwindingClassifier(); self.gex=DealerGammaProxy(); self.expected=ExpectedMoveAnalyzer(); self.compression=ChainCompressionDetector(); self.expiry_compare=ExpiryComparisonEngine()
    def analyze(self, rows: List[Dict[str, Any]], spot: float, atm: float | None, expiry_rows: Dict[str, List[Dict[str, Any]]] | None=None) -> ChainIntelligenceSnapshot:
        oi_v=self.oi_velocity.analyze(rows); an=self.anomaly.analyze(rows); depth=self.depth.analyze(rows); liq=self.liquidity.rank(rows, atm); strength=self.strength.analyze(rows, spot, atm); unw=self.unwinding.classify(rows); gex=self.gex.estimate(rows, spot); em=self.expected.analyze(rows, spot, atm); comp=self.compression.detect(rows, atm, spot); expc=self.expiry_compare.compare(expiry_rows)
        skew=self._call_put_skew(rows, atm, spot)
        metadata={'oi_velocity':oi_v,'volume_oi_anomalies':an,'depth_imbalance':depth,'liquidity_ranking':liq,'zone_strength':strength,'writing_unwinding':unw,'dealer_gamma_proxy':gex,'expected_move':em,'compression_expansion':comp,'expiry_comparison':expc,'call_put_skew_by_strike':skew}
        return ChainIntelligenceSnapshot(oi_velocity_score=oi_v['score'],volume_oi_anomaly_score=an['score'],depth_imbalance_score=depth['score'],liquidity_rank_quality=liq['quality'],expiry_comparison_score=expc['score'],call_put_skew_score=skew.get('score',0.0),zone_strength_score=sum(strength['zone_strength'].values())/max(1,len(strength['zone_strength'])),support_resistance_confidence=strength['support_resistance_confidence'],writing_unwinding_score=unw['score'],dealer_gamma_exposure=gex['net_gamma_exposure'],expected_move_low=em['low'],expected_move_high=em['high'],compression_expansion_state=comp['state'],metadata=metadata)
    def _call_put_skew(self, rows, atm, spot):
        by=[]; scores=[]
        for r in rows:
            k=float(r.get('strike') or 0); ce_iv=r.get('ce_iv'); pe_iv=r.get('pe_iv')
            if ce_iv is None or pe_iv is None: continue
            skew=float(pe_iv)-float(ce_iv)
            by.append({'strike':k,'put_call_iv_skew':round(skew,4),'zone':'ATM' if atm and abs(k-atm)<=max(50,spot*0.0025) else ('UPPER' if k>spot else 'LOWER')})
            scores.append(abs(skew)*100)
        return {'score':round(min(100,sum(scores)/max(1,len(scores))),2),'by_strike':by}
