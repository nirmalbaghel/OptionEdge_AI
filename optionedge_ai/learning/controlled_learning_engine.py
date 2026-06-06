from __future__ import annotations
from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Any, Dict, Iterable, List

@dataclass
class LearningSuggestion:
    parameter: str
    current_value: Any
    suggested_value: Any
    reason: str
    confidence: float
    mode_action: str
    requires_user_approval: bool
    timestamp: str = ''
    def to_dict(self):
        d=asdict(self); d['timestamp']=d['timestamp'] or datetime.now().isoformat(timespec='seconds'); return d

class ControlledLearningEngine:
    """Paper can auto-simulate. Live only suggests until approved."""
    def analyze(self, rejected_setups: Iterable[Dict[str,Any]], executed_trades: Iterable[Dict[str,Any]], mode:str='PAPER')->List[Dict[str,Any]]:
        text=' '.join(str(x).lower() for x in list(rejected_setups or [])[-200:])
        suggestions=[]
        if 'lunch' in text and ('continuation' in text or 'over-conservative' in text or 'missed' in text):
            suggestions.append(LearningSuggestion('lunch_chop_penalty','current_config','reduce only when trend_confidence > 80','Lunch penalty appears too strict on strong trend-continuation days.',0.72,'SIMULATE_IN_PAPER' if str(mode).upper()=='PAPER' else 'SUGGEST_ONLY_IN_LIVE',str(mode).upper()!='PAPER').to_dict())
        if 'below threshold' in text and 'trend' in text:
            suggestions.append(LearningSuggestion('adaptive_threshold_floor','current_config','paper-test lower floor for defined-risk continuation only','Rejected trend setups may be near threshold; only test in paper/replay.',0.61,'SIMULATE_IN_PAPER' if str(mode).upper()=='PAPER' else 'SUGGEST_ONLY_IN_LIVE',str(mode).upper()!='PAPER').to_dict())
        if not suggestions:
            suggestions.append(LearningSuggestion('no_change','current_config','no_change','Not enough evidence for safe calibration.',0.0,'COLLECT_MORE_DATA',False).to_dict())
        return suggestions
