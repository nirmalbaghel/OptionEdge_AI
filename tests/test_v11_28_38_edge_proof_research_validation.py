from pathlib import Path
import csv

from optionedge_ai.research_validation import ResearchValidationEngine, SetupEdgeDatabase
from optionedge_ai.institutional_proof import StrategyEdgeProofEngine

class Settings:
    def __init__(self, base): self.base=base
    def get(self,k,d=None):
        data={
            'storage.csv.base_path': str(self.base),
            'research_validation.enabled': True,
            'research_validation.min_setup_sample': 5,
            'research_validation.min_regime_sample': 5,
            'research_validation.min_oos_sample': 5,
            'research_validation.min_fold_size': 5,
            'institutional_proof.min_strategy_sample': 10,
            'institutional_proof.min_setup_sample': 5,
            'institutional_proof.min_regime_sample': 5,
            'institutional_proof.min_bootstrap_positive_edge_probability': 0.55,
        }
        return data.get(k,d)

def write_rows(base, vals):
    path=Path(base)/'trades.csv'
    with path.open('w', newline='', encoding='utf-8') as f:
        w=csv.DictWriter(f, fieldnames=['timestamp','instrument','strategy','regime','setup_key','status','r_multiple','slippage_r'])
        w.writeheader()
        for i,v in enumerate(vals):
            w.writerow({'timestamp':f'2026-05-{i%28+1:02d}T10:00:00','instrument':'NIFTY','strategy':'BULL_CALL_SPREAD','regime':'TREND_UP','setup_key':'BULL_CALL_SPREAD|NIFTY|TREND_UP|GENERIC','status':'CLOSED','r_multiple':v,'slippage_r':0.01})

def test_research_validation_live_allowed_for_robust_edge(tmp_path):
    write_rows(tmp_path, [0.3,0.2,0.4,-0.1,0.5,0.1,0.25,0.35,-0.05,0.45,0.2,0.15,0.25,0.3,0.4,0.2,0.15,0.28,0.22,0.31,0.18,0.27,0.25,0.21,0.29,0.33,0.24,0.19,0.31,0.26,0.2,0.28,0.34,0.22,0.27])
    ev=ResearchValidationEngine(Settings(tmp_path)).evaluate(instrument='NIFTY', strategy='BULL_CALL_SPREAD', regime='TREND_UP', setup_key='BULL_CALL_SPREAD|NIFTY|TREND_UP|GENERIC')
    assert ev.approved_for_paper
    assert ev.approval_status in {'RESTRICTED_LIVE','LIVE_ALLOWED','PAPER_ALLOWED'}
    assert ev.metrics['edge_metrics']['sample_size'] >= 20

def test_research_validation_disables_decayed_edge(tmp_path):
    write_rows(tmp_path, [0.3]*20 + [-0.4,-0.5,-0.3,-0.2,-0.6])
    ev=ResearchValidationEngine(Settings(tmp_path)).evaluate(instrument='NIFTY', strategy='BULL_CALL_SPREAD', regime='TREND_UP', setup_key='BULL_CALL_SPREAD|NIFTY|TREND_UP|GENERIC')
    assert ev.metrics['edge_decay']['status'] == 'DECAY_DETECTED'
    assert ev.approval_status in {'DISABLED','PAPER_ALLOWED'}

def test_strategy_edge_proof_publishes_research_metrics(tmp_path):
    write_rows(tmp_path, [0.3,0.2,0.4,-0.1,0.5,0.1,0.25,0.35,-0.05,0.45,0.2,0.15,0.25,0.3,0.4,0.2,0.15,0.28,0.22,0.31,0.18,0.27,0.25,0.21,0.29,0.33,0.24,0.19,0.31,0.26,0.2,0.28,0.34,0.22,0.27])
    check=StrategyEdgeProofEngine(Settings(tmp_path)).evaluate_candidate(instrument='NIFTY', strategy_name='BULL_CALL_SPREAD', regime='TREND_UP', mode='PAPER')
    assert 'research_validation' in check.metrics
    assert (tmp_path/'research_validation').exists()
