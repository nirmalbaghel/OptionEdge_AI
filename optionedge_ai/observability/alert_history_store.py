from __future__ import annotations
from collections import Counter
class AlertHistoryStore:
    def __init__(self): self.alerts=[]
    def add(self, alert): self.alerts.append(alert)
    def summary(self): return {"count":len(self.alerts),"by_category":dict(Counter(str(a.get('category','UNKNOWN')) for a in self.alerts if isinstance(a,dict))),"recent":self.alerts[-25:]}
