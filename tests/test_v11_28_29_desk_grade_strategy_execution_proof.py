from __future__ import annotations

import csv
from datetime import datetime, timezone, timedelta
from pathlib import Path
from types import SimpleNamespace

from optionedge_ai.contracts.enums import OptionType, TransactionType
from optionedge_ai.contracts.models import OptionChainSnapshot, OptionLeg, StrikeSelectionResult
from optionedge_ai.institutional_proof.strategy_edge_proof_engine import StrategyEdgeProofEngine
from optionedge_ai.institutional_proof.pre_trade_market_data_gate import PreTradeMarketDataGate
from optionedge_ai.institutional_proof.reconciliation_hard_gate import InstitutionalReconciliationGate
from optionedge_ai.institutional_proof.execution_recovery_engine import ExecutionRecoveryEngine
from optionedge_ai.institutional_proof.operational_proof_engine import OperationalProofEngine
from optionedge_ai.risk_reward.rr_calculator import RiskRewardCalculator
from optionedge_ai.strategies.strategy_registry import StrategyRegistry
from optionedge_ai.strike_selection.final_strike_engine import FinalStrikeEngine


class Settings:
    def __init__(self, data): self.data=data
    def get(self, k, d=None): return self.data.get(k, d)


def _chain():
    now = datetime.now(timezone.utc).isoformat()
    rows=[]
    for k in [23900,24000,24100,24200,24300,24400]:
        rows.append({"strike": k, "ce_quality": 80, "pe_quality": 80, "ce_bid": 90, "ce_ask": 92, "ce_ltp": 91, "pe_bid": 90, "pe_ask": 92, "pe_ltp": 91, "ce_bid_qty": 500, "ce_ask_qty": 500, "pe_bid_qty": 500, "pe_ask_qty": 500, "ce_ltq": 25, "pe_ltq": 25, "quote_timestamp": now})
    return OptionChainSnapshot(datetime.now(), "NIFTY", "2026-06-25", 24100, rows, atm_strike=24100, max_pain=24100, metadata={"next_expiry":"2026-07-02", "chart_direction":"BULLISH"})


def test_complex_strategies_are_no_longer_silent_debit_spread_substitutes():
    engine = FinalStrikeEngine()
    registry = {p.name:p for p in StrategyRegistry().all()}
    chain = _chain()
    ratio = engine.select(registry["ratio_spread"], chain, lot_size=30)
    assert [l.quantity for l in ratio.legs] == [30, 60]
    assert [l.transaction for l in ratio.legs] == [TransactionType.BUY, TransactionType.SELL]
    back = engine.select(registry["backspread"], chain, lot_size=30)
    assert [l.quantity for l in back.legs] == [30, 60]
    synth = engine.select(registry["synthetic_future_arbitrage"], chain, lot_size=30)
    assert [(l.option_type, l.transaction) for l in synth.legs] == [(OptionType.CE, TransactionType.BUY), (OptionType.PE, TransactionType.SELL)]
    pin = engine.select(registry["expiry_pinning"], chain, lot_size=30)
    assert len(pin.legs) == 4


def test_market_data_gate_blocks_wide_spread_low_depth_and_stale_leg_quote():
    chain = _chain()
    old = (datetime.now(timezone.utc) - timedelta(seconds=30)).isoformat()
    chain.strikes[2].update({"ce_bid": 10, "ce_ask": 15, "ce_bid_qty": 5, "ce_ask_qty": 5, "ce_ltq": 1, "quote_timestamp": old})
    leg = OptionLeg("NIFTY", chain.expiry, 24100, OptionType.CE, TransactionType.BUY, 30)
    strike = StrikeSelectionResult("bull_call_spread", chain.expiry, [leg], 80, 80, "")
    gate = PreTradeMarketDataGate(Settings({"data_quality.max_bid_ask_spread_pct": 4.0, "data_quality.max_leg_quote_age_seconds": 7, "data_quality.min_depth_qty_multiplier": 1.0}))
    result = gate.evaluate(chain, strike)
    assert not result.approved
    assert any("WIDE_BID_ASK_SPREAD" in r for r in result.reasons)
    assert any("INSUFFICIENT_ORDERBOOK_DEPTH" in r for r in result.reasons)
    assert any("STALE_LEG_QUOTE" in r for r in result.reasons)


def test_market_data_gate_blocks_zero_visible_depth_explicitly():
    chain = _chain()
    chain.strikes[2].update({"ce_bid": 90, "ce_ask": 92, "ce_bid_qty": 0, "ce_ask_qty": 0})
    leg = OptionLeg("NIFTY", chain.expiry, 24100, OptionType.CE, TransactionType.BUY, 30)
    strike = StrikeSelectionResult("bull_call_spread", chain.expiry, [leg], 80, 80, "")
    gate = PreTradeMarketDataGate(Settings({
        "data_quality.max_bid_ask_spread_pct": 4.0,
        "data_quality.max_impact_cost_pct": 100.0,
        "data_quality.min_depth_qty_multiplier": 1.0,
    }))

    result = gate.evaluate(chain, strike)

    assert not result.approved
    assert any("INSUFFICIENT_ORDERBOOK_DEPTH" in r for r in result.reasons)


def test_reconciliation_detects_quantity_product_and_unexpected_broker_positions():
    leg = SimpleNamespace(tradingsymbol="NIFTY26JUN24100CE", open_quantity=65, quantity=65, transaction=TransactionType.BUY, exchange="NFO", price=100)
    pos = SimpleNamespace(legs=[leg], product="MIS", unrealized_pnl=10)
    class Broker:
        def positions(self):
            return [{"tradingsymbol":"NIFTY26JUN24100CE","quantity":130,"exchange":"NFO","product":"NRML","average_price":101,"pnl":9}, {"tradingsymbol":"BANKNIFTY26JUN50000CE","quantity":30,"exchange":"NFO","product":"MIS"}]
        def orders(self): return []
    res = InstitutionalReconciliationGate(Broker()).evaluate([pos])
    assert not res.approved
    assert any("QUANTITY_MISMATCH" in m for m in res.mismatches)
    assert any("PRODUCT_MISMATCH" in m for m in res.mismatches)
    assert any("UNEXPECTED_BROKER_POSITION" in m for m in res.mismatches)


def test_recovery_cancels_open_orders_and_escalates_unresolved_leg():
    class Broker:
        def __init__(self): self.cancelled=[]; self.placed=0
        def orders(self):
            return [{"order_id":"O1","tradingsymbol":"NIFTY26JUN24100CE","status":"OPEN","variety":"regular"}]
        def cancel_order(self, variety, order_id): self.cancelled.append(order_id); return "ok"
        def place_raw_order(self, **kwargs): self.placed += 1; return f"R{self.placed}"
    plan=[{"leg_id":"L1","tradingsymbol":"NIFTY26JUN24100CE","close_quantity":65,"close_transaction":"SELL","exchange":"NFO"}]
    res=ExecutionRecoveryEngine(Broker(), Settings({"execution_recovery.max_retries":1})).recover_failed_exit_legs(plan, [], [{"leg_id":"L1"}])
    assert res.status == "EMERGENCY_REQUIRED"
    assert any(a.get("action") == "CANCEL_STALE_ORDER" for a in res.actions)
    assert res.unresolved_legs


def test_strategy_edge_requires_setup_oos_walkforward_and_bootstrap(tmp_path: Path):
    logdir=tmp_path
    with (logdir/"trades.csv").open("w", newline="") as f:
        w=csv.DictWriter(f, fieldnames=["timestamp","status","strategy","instrument","regime","setup_key","r_multiple","same_day_expiry","gap_type"])
        w.writeheader()
        for i in range(90):
            w.writerow({"timestamp":f"2026-01-{(i%28)+1:02d}T10:00:00","status":"CLOSED","strategy":"bull_call_spread","instrument":"NIFTY","regime":"TREND_UP","setup_key":"BULL_CALL_SPREAD|NIFTY|TREND_UP|GENERIC","r_multiple":0.18 if i%3 else -0.08,"same_day_expiry":"false","gap_type":"FLAT"})
    eng=StrategyEdgeProofEngine(Settings({"storage.csv.base_path":str(logdir),"institutional_proof.min_strategy_sample":75,"institutional_proof.min_setup_sample":40,"institutional_proof.min_regime_sample":30}))
    rep=eng.build_report("bull_call_spread","NIFTY","TREND_UP",setup_key="BULL_CALL_SPREAD|NIFTY|TREND_UP|GENERIC")
    assert rep.sample_size >= 75
    assert rep.walk_forward_pass_rate > 0
    assert rep.bootstrap_positive_edge_probability > 0.5
    assert rep.edge_quality in {"DESK_GRADE", "PROMISING"}


def test_rr_uses_iv_weighted_pop_not_uniform_grid():
    legs=[OptionLeg("NIFTY","2026-06-25",24100,OptionType.CE,TransactionType.BUY,65,100), OptionLeg("NIFTY","2026-06-25",24200,OptionType.CE,TransactionType.SELL,65,60)]
    res=RiskRewardCalculator(implied_vol=0.2, days_to_expiry=5).evaluate(24100, legs, min_rr=0.5, min_pop=0.1)
    assert "iv_weighted_pop" in res.reason
    assert 0 <= res.probability_of_profit <= 1


def test_operational_proof_blocks_without_shadow_evidence(tmp_path: Path):
    with (tmp_path/"trades.csv").open("w", newline="") as f:
        w=csv.DictWriter(f, fieldnames=["timestamp","mode","net_pnl"]); w.writeheader(); w.writerow({"timestamp":"2026-01-01T10:00:00","mode":"PAPER","net_pnl":"100"})
    rep=OperationalProofEngine(Settings({"storage.csv.base_path":str(tmp_path),"operational_proof.min_shadow_days":20})).build_report()
    assert not rep.approved_for_restricted_live
    assert any("SHADOW_DAYS_INSUFFICIENT" in r for r in rep.reasons)
