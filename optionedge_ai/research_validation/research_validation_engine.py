from __future__ import annotations
from datetime import datetime
from typing import Any, Dict, List
from .setup_edge_database import SetupEdgeDatabase
from .walk_forward_validator import WalkForwardValidator
from .out_of_sample_validator import OutOfSampleValidator
from .bootstrap_confidence_engine import BootstrapConfidenceEngine
from .edge_decay_detector import EdgeDecayDetector
from .false_positive_analyzer import FalsePositiveAnalyzer
from .missed_trade_analyzer import MissedTradeAnalyzer
from .strategy_retirement_engine import StrategyRetirementEngine
from .models import ValidationDecision

class ResearchValidationEngine:
    """Phase 8 edge proof 2.0 orchestration.

    It converts real observed strategy/setup results into an approval state:
    SHADOW_ONLY, PAPER_ALLOWED, RESTRICTED_LIVE, LIVE_ALLOWED or DISABLED.
    """
    def __init__(self, settings: Any = None):
        self.settings=settings
        get=getattr(settings,'get',lambda k,d=None:d)
        self.db=SetupEdgeDatabase(get('storage.csv.base_path','data/logs'), get('research_validation.lookback_trades',800))
        self.walk=WalkForwardValidator(get('research_validation.walk_forward_folds',5), get('research_validation.min_fold_size',12), get('research_validation.min_walk_forward_pass_rate',0.55))
        self.oos=OutOfSampleValidator(get('research_validation.oos_holdout_pct',0.30), get('research_validation.min_oos_sample',20))
        self.boot=BootstrapConfidenceEngine(get('research_validation.bootstrap_trials',1000), 42, get('research_validation.min_bootstrap_positive_edge_probability',0.62))
        self.decay=EdgeDecayDetector(get('research_validation.edge_decay_recent_window',25), get('research_validation.edge_decay_tolerance_r',0.10), get('research_validation.max_loss_cluster',3))
        self.retire=StrategyRetirementEngine(get('research_validation.min_live_confidence',72.0), get('research_validation.min_paper_confidence',45.0))
        self.min_setup_sample=int(get('research_validation.min_setup_sample',40))
        self.min_regime_sample=int(get('research_validation.min_regime_sample',30))
    def evaluate(self, *, instrument: str, strategy: str, regime: str='UNKNOWN', setup_key: str='GENERIC') -> ValidationDecision:
        rows=self.db.filter_rows(instrument=instrument, strategy=strategy)
        setup_rows=[r for r in rows if setup_key in ('','GENERIC') or str(r.get('setup_key','')).upper()==setup_key.upper()]
        regime_rows=[r for r in rows if regime in ('','UNKNOWN') or str(r.get('regime','')).upper()==regime.upper()]
        evidence=setup_rows or regime_rows or rows
        metrics=self.db.metrics(evidence).to_dict()
        wf=self.walk.validate(evidence).to_dict(); oos=self.oos.validate(evidence); boot=self.boot.evaluate(evidence).to_dict(); decay=self.decay.detect(evidence)
        fp=FalsePositiveAnalyzer().analyze(evidence); missed=MissedTradeAnalyzer().analyze(evidence)
        blockers=[]; warnings=[]
        if setup_key not in ('','GENERIC') and len(setup_rows)<self.min_setup_sample: blockers.append(f'Setup sample {len(setup_rows)} below {self.min_setup_sample}')
        if regime not in ('','UNKNOWN') and len(regime_rows)<self.min_regime_sample: blockers.append(f'Regime sample {len(regime_rows)} below {self.min_regime_sample}')
        if metrics.get('slippage_adjusted_expectancy_r',0.0) <= 0: blockers.append('Slippage-adjusted expectancy is not positive')
        if wf.get('status')=='FAIL': blockers.append('Walk-forward validation failed')
        if oos.get('status')=='FAIL': blockers.append('Out-of-sample validation failed')
        if boot.get('status')=='FAIL': warnings.append('Bootstrap robustness is weak')
        if fp.get('status')=='HIGH_FALSE_POSITIVE_RISK': warnings.append('False-positive risk is high')
        gov=self.retire.decide(metrics=metrics, walk_forward=wf, oos=oos, bootstrap=boot, decay=decay, blockers=blockers)
        status=gov['approval_status']
        reason='EDGE_VALIDATED' if status in {'RESTRICTED_LIVE','LIVE_ALLOWED'} else ('EDGE_DECAY_DETECTED' if decay.get('status')=='DECAY_DETECTED' else ('EDGE_SAMPLE_OR_ROBUSTNESS_WEAK' if blockers or warnings else 'COLLECT_MORE_EVIDENCE'))
        summary=self._summary(status, metrics, wf, oos, boot, decay)
        nxt=self._next_action(status, blockers, warnings, decay)
        return ValidationDecision(datetime.now().isoformat(timespec='seconds'), instrument.upper(), strategy.upper(), (setup_key or 'GENERIC').upper(), (regime or 'UNKNOWN').upper(), status, gov['action'], bool(gov['approved_for_live']), bool(gov['approved_for_paper']), float(gov['confidence_score']), reason, summary, nxt, {'edge_metrics':metrics,'walk_forward':wf,'out_of_sample':oos,'bootstrap':boot,'edge_decay':decay,'false_positive':fp,'missed_trade':missed,'setup_sample':len(setup_rows),'regime_sample':len(regime_rows),'strategy_sample':len(rows)}, blockers, warnings)
    def dashboard_rows(self, decision: ValidationDecision) -> Dict[str,List[Dict[str,Any]]]:
        d=decision.to_dict(); m=d.pop('metrics',{})
        summary=dict(d); summary.update(m.get('edge_metrics',{})); summary.update({'walk_forward_status':m.get('walk_forward',{}).get('status'),'oos_status':m.get('out_of_sample',{}).get('status'),'bootstrap_positive_edge_probability':m.get('bootstrap',{}).get('positive_edge_probability'),'edge_decay_status':m.get('edge_decay',{}).get('status')})
        return {'research_validation':[summary], 'strategy_approval_status':[summary], 'walk_forward_validation':[dict(summary, **m.get('walk_forward',{}))], 'out_of_sample_validation':[dict(summary, **m.get('out_of_sample',{}))], 'edge_decay':[dict(summary, **m.get('edge_decay',{}))], 'false_positive_analysis':[dict(summary, **m.get('false_positive',{}))], 'missed_trade_analysis':[dict(summary, **m.get('missed_trade',{}))]}
    def _summary(self,status,metrics,wf,oos,boot,decay):
        return f"Strategy evidence status is {status}. Sample={metrics.get('sample_size',0)}, expectancy={metrics.get('expectancy_r',0):.3f}R, walk-forward={wf.get('status')}, out-of-sample={oos.get('status')}, bootstrap positive-edge probability={boot.get('positive_edge_probability',0):.2f}, decay={decay.get('status')}."
    def _next_action(self,status,blockers,warnings,decay):
        if status=='LIVE_ALLOWED': return 'Allow only when all real-time risk, data, capital, execution and broker gates also pass.'
        if status=='RESTRICTED_LIVE': return 'Allow restricted-live/small-size only; continue monitoring slippage, broker truth and loss clusters.'
        if status=='PAPER_ALLOWED': return 'Keep strategy in PAPER until walk-forward/OOS/bootstrap evidence improves.'
        if status=='DISABLED': return 'Disable or cool down this strategy until edge recovers and loss cluster is reviewed.'
        return 'Keep in SHADOW_ONLY and collect more real market evidence.'
