from __future__ import annotations
from statistics import mean
from typing import Dict, List, Any
from .models import WalkForwardResult

class WalkForwardValidator:
    def __init__(self, folds: int = 5, min_fold_size: int = 12, min_pass_rate: float = 0.55):
        self.folds=max(2,int(folds)); self.min_fold_size=max(5,int(min_fold_size)); self.min_pass_rate=float(min_pass_rate)
    def validate(self, rows: List[Dict[str,Any]]) -> WalkForwardResult:
        vals=[float(r['r_multiple']) for r in rows if r.get('r_multiple') is not None]
        if len(vals)<self.min_fold_size*2:
            return WalkForwardResult(0,0,0.0,0.0,0.0,[], 'INSUFFICIENT_SAMPLE')
        fold_size=max(self.min_fold_size, len(vals)//self.folds)
        exps=[]; train_exps=[]
        for start in range(fold_size, len(vals), fold_size):
            test=vals[start:start+fold_size]; train=vals[:start]
            if not test: continue
            exps.append(mean(test)); train_exps.append(mean(train))
        pass_count=sum(1 for x in exps if x>0)
        pass_rate=round(pass_count/len(exps),4) if exps else 0.0
        return WalkForwardResult(len(exps), pass_count, pass_rate, round(mean(train_exps),4) if train_exps else 0.0, round(mean(exps),4) if exps else 0.0, [round(x,4) for x in exps], 'PASS' if pass_rate>=self.min_pass_rate and (mean(exps) if exps else 0)>0 else 'FAIL')
