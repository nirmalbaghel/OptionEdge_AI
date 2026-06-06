from __future__ import annotations
from typing import Any, Dict, List

class StrategyRetirementEngine:
    """Maps evidence into operational approval states used by PAPER and LIVE."""
    def __init__(self, min_live_confidence: float = 72.0, min_paper_confidence: float = 45.0):
        self.min_live_confidence=float(min_live_confidence); self.min_paper_confidence=float(min_paper_confidence)
    def decide(self, *, metrics: Dict[str,Any], walk_forward: Dict[str,Any], oos: Dict[str,Any], bootstrap: Dict[str,Any], decay: Dict[str,Any], blockers: List[str]) -> Dict[str,Any]:
        sample=int(metrics.get('sample_size',0)); exp=float(metrics.get('slippage_adjusted_expectancy_r', metrics.get('expectancy_r',0.0)) or 0.0)
        boot=float(bootstrap.get('positive_edge_probability',0.0) or 0.0); wf=str(walk_forward.get('status','')).upper(); oos_status=str(oos.get('status','')).upper(); decay_status=str(decay.get('status','')).upper()
        confidence=max(0.0,min(100.0, sample*0.35 + exp*160 + boot*25 + (15 if wf=='PASS' else 0) + (15 if oos_status=='PASS' else 0) - (20 if decay_status=='DECAY_DETECTED' else 0)))
        if blockers or decay_status=='DECAY_DETECTED':
            status='DISABLED' if decay_status=='DECAY_DETECTED' and sample>=30 else 'PAPER_ALLOWED'
            action='COOLDOWN_OR_REVIEW' if decay_status=='DECAY_DETECTED' else 'PAPER_ONLY'
        elif sample < 30:
            status='SHADOW_ONLY'; action='COLLECT_SHADOW_EVIDENCE'
        elif confidence < self.min_paper_confidence or exp<=0:
            status='PAPER_ALLOWED' if sample>=30 else 'SHADOW_ONLY'; action='PAPER_ONLY_FORWARD_VALIDATE'
        elif confidence < self.min_live_confidence or wf!='PASS' or oos_status!='PASS':
            status='RESTRICTED_LIVE' if exp>0 and boot>=0.60 else 'PAPER_ALLOWED'; action='RESTRICTED_LIVE_SMALL_SIZE' if status=='RESTRICTED_LIVE' else 'PAPER_ONLY_FORWARD_VALIDATE'
        else:
            status='LIVE_ALLOWED'; action='ALLOW_IF_ALL_RUNTIME_GATES_PASS'
        return {'approval_status':status,'action':action,'confidence_score':round(confidence,2),'approved_for_live':status in {'RESTRICTED_LIVE','LIVE_ALLOWED'},'approved_for_paper':status in {'PAPER_ALLOWED','RESTRICTED_LIVE','LIVE_ALLOWED'}}
