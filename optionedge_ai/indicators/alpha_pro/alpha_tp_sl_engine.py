from __future__ import annotations
class AlphaTpSlEngine:
    def build(self, entry, direction, atr=0.0):
        atr=float(atr or 0); entry=float(entry or 0)
        if direction=='BULLISH': return {'entry':entry,'sl':entry-atr*1.2,'target1':entry+atr*1.5,'target2':entry+atr*2.5}
        if direction=='BEARISH': return {'entry':entry,'sl':entry+atr*1.2,'target1':entry-atr*1.5,'target2':entry-atr*2.5}
        return {'entry':entry,'sl':entry,'target1':entry,'target2':entry}
