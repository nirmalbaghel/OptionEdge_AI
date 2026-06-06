from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List
from .models import IntelligenceCheck
from .utils import clamp, safe_float

@dataclass(frozen=True)
class CalibrationSuggestion:
    parameter: str
    current_value: float
    suggested_value: float
    confidence: float
    evidence_count: int
    mode_policy: str
    reason: str
    def to_dict(self)->Dict[str,Any]: return dict(self.__dict__)

class AdaptiveLearningCalibratorV2:
    """Controlled learning layer.

    PAPER mode may simulate/apply low-risk calibration. LIVE mode is advisory
    until enough evidence exists and user approval is explicitly enabled.
    """
    def __init__(self, settings: Any=None, state_path: str='data/state/adaptive_calibration_v2.json')->None:
        self.settings=settings; self.state_path=Path(state_path)
    def _get(self,key:str,default:Any=None)->Any:
        getter=getattr(self.settings,'get',None); return getter(key,default) if callable(getter) else default
    def evaluate(self, *, mode: str|None=None, performance: Dict[str,Any]|None=None, replay_evidence: Iterable[Dict[str,Any]]|None=None, trend_context: Dict[str,Any]|None=None)->IntelligenceCheck:
        mode=str(mode or '').upper(); performance=performance or {}; evidence=list(replay_evidence or [])
        min_evidence=int(safe_float(self._get('adaptive_learning.min_evidence_count', 20),20))
        live_requires=bool(self._get('adaptive_learning.live_requires_user_approval', True))
        paper_auto=bool(self._get('adaptive_learning.paper_auto_apply', False))
        suggestions: List[CalibrationSuggestion]=[]
        score=76.0; warnings=[]; reasons=['Adaptive learning review completed.']
        missed=[e for e in evidence if str(e.get('verdict','')).upper() in {'OVER_CONSERVATIVE','MISSED_OPPORTUNITY'}]
        false_pos=[e for e in evidence if str(e.get('verdict','')).upper() in {'BAD_APPROVAL','LOSS_AFTER_APPROVAL'}]
        if len(missed)>=min_evidence:
            suggestions.append(CalibrationSuggestion('lunch_chop_penalty', safe_float(self._get('adaptive_threshold.lunch_chop_penalty', 8),8), safe_float(self._get('adaptive_threshold.lunch_chop_penalty', 8),8)*0.8, 72.0, len(missed), 'PAPER_AUTO_LIVE_ADVISORY', 'Repeated over-conservative rejections during valid trend-continuation setups.'))
        if len(false_pos)>=max(5,min_evidence//2):
            suggestions.append(CalibrationSuggestion('min_execute_score', safe_float(self._get('trade_intelligence.min_execute_score',85),85), safe_float(self._get('trade_intelligence.min_execute_score',85),85)+3, 78.0, len(false_pos), 'ADVISORY_RAISE_SAFETY', 'Recent approvals underperformed; execution threshold should be stricter.'))
        action='NO_CHANGE'
        if suggestions:
            action='SUGGEST_ONLY'
            if mode=='PAPER' and paper_auto:
                action='PAPER_AUTO_APPLY_SIMULATED'
            elif mode=='LIVE' and live_requires:
                action='LIVE_USER_APPROVAL_REQUIRED'
            warnings.append('Calibration suggestions available; live mode stays advisory unless explicitly approved.')
        metrics={'mode':mode,'suggestions':[s.to_dict() for s in suggestions],'evidence_count':len(evidence),'missed_count':len(missed),'false_positive_count':len(false_pos),'paper_auto_apply':paper_auto,'live_requires_user_approval':live_requires}
        return IntelligenceCheck('adaptive_learning_calibrator_v2', True, action, round(clamp(score),2), 'WARN' if suggestions else 'INFO', reasons, warnings, metrics)
    def persist_suggestions(self, suggestions: List[Dict[str,Any]])->None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(json.dumps({'suggestions':suggestions},indent=2),encoding='utf-8')
