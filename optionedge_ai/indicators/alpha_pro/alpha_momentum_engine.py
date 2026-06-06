from __future__ import annotations
class AlphaMomentumEngine:
    def score(self, indicator_results):
        vals=[float(getattr(r,'score',0) if not isinstance(r,dict) else r.get('score',0)) for r in indicator_results]
        return {'momentum_score': sum(vals)/max(len(vals),1), 'quality': 'HIGH' if vals and sum(vals)/len(vals)>65 else 'NORMAL'}
