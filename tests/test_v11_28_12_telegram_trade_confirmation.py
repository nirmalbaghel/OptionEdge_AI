from types import SimpleNamespace
from optionedge_ai.notifications.telegram_trade_confirmation import TelegramTradeConfirmationGate
from optionedge_ai.contracts.enums import TradingMode

class S:
    def __init__(self, data): self.data=data
    def get(self, k, d=None):
        cur=self.data
        for p in k.split('.'):
            if not isinstance(cur, dict) or p not in cur: return d
            cur=cur[p]
        return cur

def plan(mode=TradingMode.PAPER):
    return SimpleNamespace(mode=mode, strategy_name='bull_call_spread', instrument='NIFTY', legs=[], order_type='MARKET', product='MIS', entry=None, risk_reward=None, exit_plan=None, decision_id='DEC-1')

def decision():
    return SimpleNamespace(decision_id='DEC-1', instrument='NIFTY', selected_strategy='bull_call_spread', final_score=88.0, decision_intelligence={'trade_intelligence_pre_score': 82})

def test_confirmation_disabled_bypasses():
    gate=TelegramTradeConfirmationGate(S({'trade_confirmation': {'enabled': False}}))
    res=gate.request_approval(decision(), plan())
    assert res.approved is True
    assert 'BYPASSED' in res.status

def test_enabled_missing_config_rejects_fail_closed():
    gate=TelegramTradeConfirmationGate(S({'trade_confirmation': {'enabled': True, 'timeout_seconds': 1}}))
    res=gate.request_approval(decision(), plan())
    assert res.approved is False
    assert res.status == 'TELEGRAM_CONFIG_MISSING'

def test_enabled_missing_config_can_fail_open_when_explicit():
    gate=TelegramTradeConfirmationGate(S({'trade_confirmation': {'enabled': True, 'fail_open_when_telegram_unavailable': True}}))
    res=gate.request_approval(decision(), plan())
    assert res.approved is True
    assert 'FAIL_OPEN' in res.status

def test_mode_filter_bypasses_research():
    gate=TelegramTradeConfirmationGate(S({'trade_confirmation': {'enabled': True, 'apply_modes': ['PAPER','LIVE']}}))
    res=gate.request_approval(decision(), plan(TradingMode.RESEARCH))
    assert res.approved is True
    assert 'BYPASSED' in res.status
