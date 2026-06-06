from __future__ import annotations
from statistics import mean
from typing import Any, Dict, List

class EdgeDecayDetector:
    def __init__(self, recent_window: int = 25, decay_tolerance_r: float = 0.10, max_loss_cluster: int = 3):
        self.recent_window=int(recent_window); self.decay_tolerance_r=float(decay_tolerance_r); self.max_loss_cluster=int(max_loss_cluster)
    def detect(self, rows: List[Dict[str,Any]]) -> Dict[str,Any]:
        vals=[float(r['r_multiple']) for r in rows if r.get('r_multiple') is not None]
        if len(vals)<max(10,self.recent_window):
            return {'status':'INSUFFICIENT_SAMPLE','recent_expectancy_r':0.0,'previous_expectancy_r':0.0,'loss_cluster':0,'action':'COLLECT_MORE_EVIDENCE'}
        recent=vals[-self.recent_window:]; prev=vals[:-self.recent_window] or vals
        loss_cluster=0
        for v in reversed(vals):
            if v<0: loss_cluster+=1
            else: break
        recent_exp=mean(recent); prev_exp=mean(prev)
        decayed=recent_exp < prev_exp - self.decay_tolerance_r or loss_cluster>=self.max_loss_cluster
        return {'status':'DECAY_DETECTED' if decayed else 'STABLE','recent_expectancy_r':round(recent_exp,4),'previous_expectancy_r':round(prev_exp,4),'loss_cluster':loss_cluster,'action':'AUTO_DOWNGRADE_OR_COOLDOWN' if decayed else 'KEEP_CURRENT_APPROVAL'}
