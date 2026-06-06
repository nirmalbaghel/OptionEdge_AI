from datetime import datetime
from optionedge_ai.position_management import PositionLifecycleTracker, PartialExitEngine
from optionedge_ai.position_management.models import ManagedPosition, PositionLegState

class DummySettings:
    def __init__(self):
        self.d = {
            'partial_exit.enabled': True,
            'partial_exit.stages': [{'name':'TP1','exit_percent':50,'trigger_type':'RR_MULTIPLE','trigger_value':1.0,'move_remaining_sl_to':'BREAKEVEN','trail_remaining':True}],
            'partial_exit.trailing.enabled': True,
            'partial_exit.trailing.points': 10,
            'partial_exit.breakeven.buffer_points': 0,
        }
    def get(self,k,default=None): return self.d.get(k, default)

def test_partial_exit_rr_multiple_generates_half_exit():
    p = ManagedPosition('7.3.0','T1','D1','S1','NIFTY','bull_call_spread','PAPER','OPEN',datetime.now().isoformat(),[PositionLegState('L1','NIFTY','2026-05-26',23600,'CE','BUY',100,100,100,last_price=120)],100,90,130,100,100,1.5,10,1000)
    engine = PartialExitEngine(DummySettings())
    d = engine.evaluate(p, {'current_price': 120, 'prices_by_symbol': {'NIFTY-23600-CE': 120}})
    assert d.status == 'EXIT_ACTIONS'
    assert d.actions[0].exit_quantity == 50
    assert p.breakeven_armed is True

def test_live_readiness_blocks_unresolved_live_leg():
    from optionedge_ai.execution.live_readiness import LiveReadinessChecker
    from optionedge_ai.contracts.models import ExecutionPlan, EntrySignal, RiskRewardResult, OptionLeg
    from optionedge_ai.contracts.enums import TradingMode, OptionType, TransactionType, OrderType
    s = DummySettings(); s.d.update({'decision_policy.same_logic_across_modes': True, 'decision_policy.mode_specific_decision_override_allowed': False})
    leg = OptionLeg('NIFTY','2026-05-26',23600,OptionType.CE,TransactionType.BUY,50,100)
    plan = ExecutionPlan(TradingMode.LIVE,'test','NIFTY',[leg],OrderType.MARKET,'MIS',EntrySignal(True,'MARKET',100,90,130,None,'ok'),RiskRewardResult(1000,500,2,[1],.5,100,True,"ok"))
    r = LiveReadinessChecker(s).evaluate_plan(plan)
    assert not r.approved
    assert any('TRADINGSYMBOL_MISSING' in x for x in r.reasons)
