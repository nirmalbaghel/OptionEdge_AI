from __future__ import annotations

import csv
from pathlib import Path
from types import SimpleNamespace

from optionedge_ai.institutional_proof import (
    StrategyEdgeProofEngine,
    ExecutionRecoveryEngine,
    InstitutionalReconciliationGate,
    PreTradeMarketDataGate,
)


class Settings:
    def __init__(self, data):
        self.data = data
    def get(self, key, default=None):
        cur = self.data
        for part in key.split('.'):
            if not isinstance(cur, dict) or part not in cur:
                return default
            cur = cur[part]
        return cur


def test_strategy_edge_blocks_live_when_sample_insufficient(tmp_path: Path):
    base = tmp_path / 'logs'
    base.mkdir()
    with (base / 'trades.csv').open('w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=['timestamp','status','instrument','strategy','net_pnl','initial_risk_amount'])
        w.writeheader()
        w.writerow({'timestamp':'2026-05-01','status':'CLOSED','instrument':'BANKNIFTY','strategy':'bull_call_spread','net_pnl':'100','initial_risk_amount':'100'})
    eng = StrategyEdgeProofEngine(Settings({'storage': {'csv': {'base_path': str(base)}}, 'institutional_proof': {'min_strategy_sample': 5}}))
    chk = eng.evaluate_candidate(instrument='BANKNIFTY', strategy_name='bull_call_spread', mode='LIVE')
    assert chk.approved is False
    assert chk.severity == 'BLOCK'
    assert 'EDGE_SAMPLE_INSUFFICIENT' in ';'.join(chk.reasons)


def test_strategy_edge_allows_paper_forward_validation_when_sample_insufficient(tmp_path: Path):
    (tmp_path / 'logs').mkdir()
    eng = StrategyEdgeProofEngine(Settings({'storage': {'csv': {'base_path': str(tmp_path / 'logs')}}, 'institutional_proof': {'min_strategy_sample': 5}}))
    chk = eng.evaluate_candidate(instrument='NIFTY', strategy_name='bear_put_spread', mode='PAPER')
    assert chk.approved is True
    assert chk.action == 'ALLOW_FORWARD_VALIDATE'
    assert chk.warnings


class Broker:
    def __init__(self):
        self.placed = []
    def place_raw_order(self, **kwargs):
        self.placed.append(kwargs)
        return f"OID{len(self.placed)}"
    def orders(self):
        return [{'order_id': f'OID{i+1}', 'status': 'COMPLETE', 'filled_quantity': o['quantity'], 'quantity': o['quantity'], 'average_price': 10.0} for i, o in enumerate(self.placed)]


def test_execution_recovery_retries_unfilled_failed_leg():
    broker = Broker()
    eng = ExecutionRecoveryEngine(broker, Settings({'execution_recovery': {'max_retries': 1}}))
    close_plan = [{'leg_id':'L1','exchange':'NFO','tradingsymbol':'BANKNIFTYCE','close_transaction':'SELL','close_quantity':30}]
    result = eng.recover_failed_exit_legs(close_plan, receipts=[{'leg_id':'L1','filled_quantity':0,'status':'REJECTED'}], failures=[{'leg_id':'L1'}])
    assert result.status == 'REPAIRED_CONFIRMED'
    assert broker.placed[0]['quantity'] == 30
    assert broker.placed[0]['tradingsymbol'] == 'BANKNIFTYCE'


def test_reconciliation_gate_blocks_unexpected_broker_position():
    class B:
        def positions(self): return {'net': [{'tradingsymbol':'BANKNIFTYCE','quantity':30}, {'tradingsymbol':'NAKEDPE','quantity':30}]}
        def orders(self): return []
    leg = SimpleNamespace(tradingsymbol='BANKNIFTYCE', open_quantity=30)
    pos = SimpleNamespace(legs=[leg])
    gate = InstitutionalReconciliationGate(B(), Settings({}))
    result = gate.evaluate([pos])
    assert result.approved is False
    assert any('UNEXPECTED_BROKER_POSITION:NAKEDPE' in m for m in result.mismatches)


def test_pre_trade_market_data_gate_blocks_missing_bid_ask():
    chain = SimpleNamespace(strikes=[{'strike': 24000, 'ce_ltp': 10, 'ce_bid': 0, 'ce_ask': 11}], stale_rows=0)
    leg = SimpleNamespace(strike=24000, option_type='CE')
    strike = SimpleNamespace(legs=[leg])
    gate = PreTradeMarketDataGate(Settings({'data_quality': {'require_bid_ask_for_execution': True}}))
    result = gate.evaluate(chain, strike)
    assert result.approved is False
    assert 'INVALID_OR_MISSING_BID_ASK' in ';'.join(result.reasons)
