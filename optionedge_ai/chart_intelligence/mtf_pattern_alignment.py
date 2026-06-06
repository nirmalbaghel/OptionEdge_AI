from __future__ import annotations
from collections import Counter
from typing import Dict, List
from optionedge_ai.contracts.models import ChartPatternSignal
class MTFPatternAlignment:
    DEFAULT_WEIGHTS={'1m':0.12,'3m':0.18,'5m':0.28,'15m':0.30,'30m':0.12,'day':0.20}
    def align(self, signals_by_tf: Dict[str, List[ChartPatternSignal]], primary='5m', higher='15m') -> Dict[str, object]:
        scores={'BULLISH':0.0,'BEARISH':0.0,'NEUTRAL':0.0}
        for tf,sigs in signals_by_tf.items():
            w=self.DEFAULT_WEIGHTS.get(tf,0.12)
            for s in sigs:
                scores[s.direction]=scores.get(s.direction,0.0)+w*(s.confidence/100.0)
        direction=max(scores, key=scores.get) if scores else 'NEUTRAL'
        raw=scores.get(direction,0.0)
        total=sum(scores.values()) or 1.0
        confidence=min(100.0, max(0.0, raw/total*100))
        primary_dirs={s.direction for s in signals_by_tf.get(primary,[])}
        higher_dirs={s.direction for s in signals_by_tf.get(higher,[])}
        aligned = direction != 'NEUTRAL' and direction in primary_dirs and direction in higher_dirs
        if aligned: confidence=min(100, confidence+12)
        reasons=[f'MTF direction {direction}', f'Weighted directional confidence {confidence:.1f}']
        if aligned: reasons.append(f'{primary}+{higher} aligned')
        else: reasons.append('Primary/higher timeframe alignment incomplete')
        return {'direction':direction,'confidence':round(confidence,2),'aligned':aligned,'scores':scores,'reasons':reasons}
