from __future__ import annotations
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, Iterable, List, Optional
from optionedge_ai.common.numerics import clamp, safe_float

@dataclass
class FusionInput:
    name: str
    direction: str
    score: float
    confidence: float
    weight: float = 1.0
    category: str = "GENERIC"
    reasons: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

@dataclass
class FusionResult:
    direction: str
    confidence: float
    trade_grade: str
    final_score: float
    approved_for_next_gate: bool
    conflict_score: float
    reasons: List[str]
    conflicts: List[str]
    component_scores: Dict[str, float]
    metadata: Dict[str, Any] = field(default_factory=dict)
    def to_dict(self) -> Dict[str, Any]: return asdict(self)

class DecisionFusionEngine:
    """Institutional-style weighted signal fusion with conflict penalty.

    This engine combines scanner, indicator, chart, options, greeks, regime,
    professional context and risk/reward signals into one explainable result.
    """
    DEFAULT_WEIGHTS = {"REGIME":1.25,"CHART":1.15,"SMART_MONEY":0.9,"OPTION_CHAIN":1.3,"GREEKS":1.1,"INDICATOR":0.75,"SCANNER":0.75,"RISK_REWARD":1.5,"PROFESSIONAL_CONTEXT":0.8}
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.config=config or {}; self.weights={**self.DEFAULT_WEIGHTS, **(self.config.get("weights") or {})}; self.min_score=safe_float(self.config.get("min_final_score",65),65); self.max_conflict=safe_float(self.config.get("max_conflict_score",45),45)
    def fuse(self, signals: Iterable[Any]) -> FusionResult:
        inputs=[self._coerce(s) for s in signals if s is not None]
        bull=bear=neutral=0.0; comp={}; reasons=[]; conflicts=[]
        for s in inputs:
            w=s.weight*self.weights.get(str(s.category).upper(),1.0); contribution=abs(s.score)*(s.confidence/100.0)*w
            comp[f"{s.category}:{s.name}"]=round(contribution if s.direction=="BULLISH" else -contribution if s.direction=="BEARISH" else 0,2)
            reasons += [f"{s.name}: {r}" for r in s.reasons[:2]]
            if s.direction=="BULLISH": bull+=contribution
            elif s.direction=="BEARISH": bear+=contribution
            else: neutral+=contribution*0.25
        total=bull+bear+neutral
        edge=bull-bear
        direction="BULLISH" if edge>8 else "BEARISH" if edge<-8 else "NEUTRAL"
        conflict=min(bull,bear)/max(max(bull,bear),1.0)*100 if bull and bear else 0.0
        if conflict>self.max_conflict:
            conflicts.append(f"High signal conflict {round(conflict,1)}%")
        conf=clamp(abs(edge)/max(total,1.0)*100.0)
        final=clamp(abs(edge)/max(len(inputs),1.0))
        grade=self._grade(final, conf, conflict)
        approved = direction != "NEUTRAL" and final >= self.min_score and conflict <= self.max_conflict
        return FusionResult(direction,round(conf,2),grade,round(final,2),approved,round(conflict,2),reasons[:12],conflicts,comp,{"bull_weight":bull,"bear_weight":bear,"neutral_weight":neutral,"input_count":len(inputs)})
    def _grade(self, score: float, confidence: float, conflict: float) -> str:
        adjusted=score*0.65+confidence*0.35-conflict*0.35
        return "A+" if adjusted>=85 else "A" if adjusted>=75 else "B" if adjusted>=62 else "C" if adjusted>=50 else "REJECT"
    def _coerce(self, raw: Any) -> FusionInput:
        if isinstance(raw,FusionInput): return raw
        if hasattr(raw,"to_dict"): raw=raw.to_dict()
        if not isinstance(raw,dict): raw={"name":raw.__class__.__name__}
        return FusionInput(name=str(raw.get("name") or raw.get("signal_type") or raw.get("event_type") or "signal"),direction=str(raw.get("direction") or raw.get("final_direction") or "NEUTRAL").upper(),score=safe_float(raw.get("score") or raw.get("final_score") or raw.get("chart_score")),confidence=safe_float(raw.get("confidence") or raw.get("primary_pattern_confidence") or raw.get("score") or 0),weight=safe_float(raw.get("weight"),1.0),category=str(raw.get("category") or raw.get("source") or "GENERIC").upper(),reasons=list(raw.get("reasons") or raw.get("reason") if isinstance(raw.get("reason"),list) else [raw.get("reason")] if raw.get("reason") else []),metadata=dict(raw.get("metadata") or {}))
