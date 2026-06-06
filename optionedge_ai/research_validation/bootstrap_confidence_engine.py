from __future__ import annotations
import random
from statistics import mean
from typing import Any, Dict, List
from .models import BootstrapResult

class BootstrapConfidenceEngine:
    def __init__(self, trials: int = 1000, seed: int = 42, min_positive_prob: float = 0.62):
        self.trials=int(trials); self.seed=seed; self.min_positive_prob=float(min_positive_prob)
    def evaluate(self, rows: List[Dict[str,Any]]) -> BootstrapResult:
        vals=[float(r['r_multiple']) for r in rows if r.get('r_multiple') is not None]
        if len(vals)<5: return BootstrapResult(0,0.0,0.0,0.0,1.0,'INSUFFICIENT_SAMPLE')
        rng=random.Random(self.seed); n=len(vals); means=[]
        trials=max(200,min(self.trials, max(200,n*20)))
        for _ in range(trials): means.append(mean(vals[rng.randrange(n)] for __ in range(n)))
        means.sort(); lo=means[int(0.025*len(means))]; hi=means[min(len(means)-1,int(0.975*len(means)))]
        pos=sum(1 for x in means if x>0)/len(means); p=1-pos
        return BootstrapResult(trials, round(lo,4), round(hi,4), round(pos,4), round(p,4), 'PASS' if pos>=self.min_positive_prob and hi>0 else 'FAIL')
