from dataclasses import dataclass
from optionedge_ai.self_governance import SelfGovernanceEngine
from optionedge_ai.contracts.models import ExecutionPlan, OptionLeg, EntrySignal, RiskRewardResult
from optionedge_ai.contracts.enums import TradingMode, OrderType, OptionType, TransactionType

class Settings:
    def __init__(self, data): self.data=data
    def get(self, dotted, default=None):
        cur=self.data
        for p in dotted.split('.'):
            if not isinstance(cur, dict) or p not in cur: return default
            cur=cur[p]
        return cur

@dataclass
class D:
    selected_strategy='bull_call_spread'
    final_score=82.0
    risk_snapshot=None
    risk_reward=None


def make_engine(mode='ADVISORY'):
    return SelfGovernanceEngine(Settings({'self_governance': {'enabled': True, 'mode': mode, 'emergency_always_blocks': True, 'capital_throttle': {'defensive_size_multiplier': 0.5, 'caution_size_multiplier': 0.75}, 'thresholds': {'min_data_truth_score': 70, 'loss_cluster_count': 3}, 'mode_thresholds': {'caution_below':78, 'defensive_below':62}}}))


def test_advisory_critical_data_truth_blocks():
    eng=make_engine('ADVISORY')
    r=eng.evaluate(decision=D(), mode='PAPER', context={'data_truth_status':'BLOCKED','data_truth_score':20})
    assert not r.approved
    assert r.system_mode == 'EMERGENCY'
    assert r.trade_permission == 'BLOCK_NEW_TRADES'


def test_warning_degrades_without_blocking():
    eng=make_engine('LIVE_GATE')
    r=eng.evaluate(decision=D(), mode='LIVE', context={'execution_quality_score':40, 'data_truth_score':90})
    assert r.approved
    assert r.system_mode in {'CAUTION','DEFENSIVE'}
    assert r.size_multiplier <= 1.0
    assert r.trade_permission != 'BLOCK_NEW_TRADES'


def test_size_multiplier_preserves_lot_multiple():
    eng=make_engine('ADVISORY')
    leg=OptionLeg('BANKNIFTY','2026-05-28',52000,OptionType.CE,TransactionType.BUY,90,price=100,lot_size=30)
    plan=ExecutionPlan(TradingMode.PAPER,'bull_call_spread','BANKNIFTY',[leg],OrderType.MARKET,'MIS',EntrySignal(True,"BREAKOUT",52000,51900,52200,None,"test",[]),RiskRewardResult(100,50,2.0,[52100],0.55,15.0,True,"ok"))
    rp=eng.apply_size_multiplier(plan,0.5)
    assert rp.legs[0].quantity == 30
    assert rp.legs[0].quantity % rp.legs[0].lot_size == 0
