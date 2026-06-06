from __future__ import annotations
from typing import Any, Dict, List
from optionedge_ai.contracts.models import ChartPatternSignal
class PatternConfidenceScorer:
    def score(self, signals: List[ChartPatternSignal], volume_score: float, vwap_score: float, sr_score: float, require_mtf: bool, mtf_aligned: bool) -> Dict[str, Any]:
        if not signals: return {'score':0.0,'approved':False,'reasons':['No chart pattern signals']}
        directional=[s for s in signals if s.direction!='NEUTRAL']
        base=sum(s.confidence for s in directional)/max(len(directional),1) if directional else sum(s.confidence for s in signals)/len(signals)
        score=base*0.55 + volume_score*0.15 + vwap_score*0.15 + sr_score*0.15
        reasons=[f'Pattern base confidence {base:.1f}', f'Volume score {volume_score:.1f}', f'VWAP score {vwap_score:.1f}', f'S/R score {sr_score:.1f}']
        if require_mtf and not mtf_aligned:
            score-=22; reasons.append('Penalty: required MTF alignment not present')
        if mtf_aligned:
            score+=8; reasons.append('Bonus: MTF alignment confirmed')
        return {'score':round(max(0,min(100,score)),2),'approved':score>=55 and (not require_mtf or mtf_aligned),'reasons':reasons}
