from __future__ import annotations
class AlphaSignalEngine:
    def fuse(self, parts):
        vals=[float(v) for v in parts.values() if isinstance(v,(int,float))]
        return {'alpha_score': sum(vals)/max(len(vals),1), 'parts': parts}
