from __future__ import annotations
from statistics import mean
from typing import Any, Dict, List
from .models import EdgeMetrics
from .setup_edge_database import SetupEdgeDatabase

class OutOfSampleValidator:
    def __init__(self, holdout_pct: float = 0.30, min_oos_sample: int = 20):
        self.holdout_pct=max(0.1,min(0.5,float(holdout_pct))); self.min_oos_sample=int(min_oos_sample)
    def validate(self, rows: List[Dict[str,Any]]) -> Dict[str,Any]:
        if not rows: return {'status':'INSUFFICIENT_SAMPLE','oos_sample':0,'oos_expectancy_r':0.0,'train_expectancy_r':0.0}
        cut=max(1,int(len(rows)*(1-self.holdout_pct)))
        train=rows[:cut]; oos=rows[cut:]
        db=SetupEdgeDatabase()
        tm=db.metrics(train); om=db.metrics(oos)
        status='PASS' if om.sample_size>=self.min_oos_sample and om.slippage_adjusted_expectancy_r>0 else 'FAIL' if om.sample_size>=self.min_oos_sample else 'INSUFFICIENT_SAMPLE'
        return {'status':status,'train_sample':tm.sample_size,'oos_sample':om.sample_size,'train_expectancy_r':tm.expectancy_r,'oos_expectancy_r':om.expectancy_r,'oos_slippage_adjusted_expectancy_r':om.slippage_adjusted_expectancy_r}
