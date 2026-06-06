from __future__ import annotations
from contextlib import contextmanager
from time import perf_counter
from typing import Dict, Any
class LatencyMonitor:
    def __init__(self): self.samples=[]
    @contextmanager
    def measure(self, stage: str):
        start=perf_counter(); err=None
        try: yield
        except Exception as exc: err=str(exc); raise
        finally: self.samples.append({"stage":stage,"latency_ms":round((perf_counter()-start)*1000,3),"error":err})
    def summary(self) -> Dict[str, Any]:
        return {"samples":len(self.samples),"max_latency_ms":max([s['latency_ms'] for s in self.samples], default=0),"stages":self.samples[-50:]}
