from __future__ import annotations
class AlphaTrendEngine:
    def score(self, signals):
        bull=sum(s.get('score',0) for s in signals if s.get('direction')=='BULLISH')
        bear=sum(s.get('score',0) for s in signals if s.get('direction')=='BEARISH')
        return {'direction':'BULLISH' if bull>bear else 'BEARISH' if bear>bull else 'NEUTRAL','score':max(bull,bear)/max(len(signals),1)}
