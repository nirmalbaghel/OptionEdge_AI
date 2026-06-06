from __future__ import annotations
from collections import Counter
class ErrorTracker:
    def __init__(self): self.errors=[]
    def record(self, stage: str, error: Exception | str): self.errors.append({"stage":stage,"error":str(error)})
    def summary(self): return {"count":len(self.errors),"by_stage":dict(Counter(e['stage'] for e in self.errors)),"recent":self.errors[-20:]}
