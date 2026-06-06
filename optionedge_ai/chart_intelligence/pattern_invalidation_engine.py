from __future__ import annotations
from typing import List, Optional
from optionedge_ai.contracts.models import ChartPatternSignal
class PatternInvalidationEngine:
    def derive(self, signals: List[ChartPatternSignal], direction: str) -> dict:
        vals=[s.invalidation_level for s in signals if s.direction in {direction,'NEUTRAL'} and s.invalidation_level is not None]
        targets=[s.target_level for s in signals if s.direction in {direction,'NEUTRAL'} and s.target_level is not None]
        if direction=='BULLISH':
            invalid=min(vals) if vals else None; target=max(targets) if targets else None
        elif direction=='BEARISH':
            invalid=max(vals) if vals else None; target=min(targets) if targets else None
        else:
            invalid=None; target=None
        return {'invalidation_level':invalid,'target_level':target,'rules':[{'type':'PATTERN_INVALIDATION','direction':direction,'level':invalid},{'type':'PATTERN_TARGET','direction':direction,'level':target}]}
