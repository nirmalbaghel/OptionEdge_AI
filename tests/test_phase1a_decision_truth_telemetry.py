from __future__ import annotations

from datetime import datetime

from optionedge_ai.contracts.enums import DecisionStatus, MarketRegime, OptionType, TransactionType, TradingMode
from optionedge_ai.contracts.models import (
    OptionChainSnapshot,
    OptionLeg,
    RegimeSnapshot,
    RiskRewardResult,
    StrikeSelectionResult,
    StrategyDecision,
)
from optionedge_ai.decision_truth import DecisionTruthProofBuilder, StrategyDecisionTruth
from optionedge_ai.decision_truth.latency_profiler import DecisionLatencyProfiler


def _chain():
    rows = [
        {
            "strike": 24100,
            "ce_bid": 90,
            "ce_ask": 92,
            "ce_bid_qty": 500,
            "ce_ask_qty": 450,
            "ce_ltp": 91,
            "pe_bid": 80,
            "pe_ask": 83,
            "pe_bid_qty": 400,
            "pe_ask_qty": 420,
            "pe_ltp": 81,
        },
        {
            "strike": 24200,
            "ce_bid": 55,
            "ce_ask": 60,
            "ce_bid_qty": 300,
            "ce_ask_qty": 250,
            "ce_ltp": 57,
            "pe_bid": 115,
            "pe_ask": 118,
            "pe_bid_qty": 400,
            "pe_ask_qty": 420,
            "pe_ltp": 116,
        },
    ]
    return OptionChainSnapshot(datetime.now(), "NIFTY", "2026-06-25", 24100, rows, atm_strike=24100)


def test_strategy_decision_truth_model_creation():
    truth = StrategyDecisionTruth(
        symbol="NIFTY",
        mode="PAPER",
        market_view="BULLISH",
        tradable_opportunity_status="UNKNOWN_PROOF_ONLY",
        selected_strategy="bull_call_spread",
        selected_expiry="2026-06-25",
        final_decision="NO_TRADE",
        warnings=["PROOF_ONLY"],
    )
    data = truth.to_dict()
    assert data["symbol"] == "NIFTY"
    assert data["mode"] == "PAPER"
    assert data["selected_strategy"] == "bull_call_spread"
    assert data["warnings"] == ["PROOF_ONLY"]


def test_decision_latency_profiler_stage_timing_and_sla():
    profiler = DecisionLatencyProfiler("DEC-1", "NIFTY", "PAPER", warn_ms=1, breach_ms=1000)
    with profiler.stage("snapshot_fetch"):
        sum(range(1000))
    summary = profiler.finish()
    assert summary.stage_timings_ms["snapshot_fetch"] >= 0
    assert summary.total_decision_ms >= 0
    assert summary.slowest_stage in summary.stage_timings_ms
    assert summary.sla_status in {"OK", "WARN", "BREACH"}


def test_leg_price_source_proof_bid_ask_midpoint_ltp_and_missing():
    builder = DecisionTruthProofBuilder()
    chain = _chain()
    bid_ask_leg = OptionLeg("NIFTY", chain.expiry, 24100, OptionType.CE, TransactionType.BUY, 50, 92)
    midpoint_leg = OptionLeg("NIFTY", chain.expiry, 24100, OptionType.CE, TransactionType.SELL, 50, 91)
    ltp_leg = OptionLeg("NIFTY", chain.expiry, 24200, OptionType.CE, TransactionType.BUY, 50, 57)
    missing_leg = OptionLeg("NIFTY", chain.expiry, 24300, OptionType.CE, TransactionType.BUY, 50, None)
    strike = StrikeSelectionResult("test", chain.expiry, [bid_ask_leg, midpoint_leg, ltp_leg, missing_leg], 80, 80, "")
    proofs = builder.build_leg_price_proofs(strike, chain)
    assert proofs[0].price_source == "BID_ASK"
    assert proofs[1].price_source == "MIDPOINT"
    assert proofs[2].price_source == "LTP"
    assert proofs[3].price_source == "MISSING"
    assert proofs[0].bid == 90 and proofs[0].ask == 92
    assert proofs[0].spread_width_abs == 2
    assert proofs[0].executable_bid_ask_available is True


def test_rr_input_proof_executable_vs_midpoint_ltp_proxy():
    builder = DecisionTruthProofBuilder()
    chain = _chain()
    rr = RiskRewardResult(1000, 500, 2.0, [], 0.52, 100.0, True, "ok", cost_adjusted_rr=1.8)
    executable_strike = StrikeSelectionResult(
        "bull_call_spread",
        chain.expiry,
        [
            OptionLeg("NIFTY", chain.expiry, 24100, OptionType.CE, TransactionType.BUY, 50, 92),
            OptionLeg("NIFTY", chain.expiry, 24200, OptionType.CE, TransactionType.SELL, 50, 55),
        ],
        80,
        80,
        "",
    )
    executable_proof = builder.build_rr_input_proof(rr, builder.build_leg_price_proofs(executable_strike, chain))
    assert executable_proof.input_source == "EXECUTABLE_BID_ASK"
    assert executable_proof.executable_rr_available is True

    midpoint_strike = StrikeSelectionResult(
        "bull_call_spread",
        chain.expiry,
        [OptionLeg("NIFTY", chain.expiry, 24100, OptionType.CE, TransactionType.BUY, 50, 91)],
        80,
        80,
        "",
    )
    midpoint_proof = builder.build_rr_input_proof(rr, builder.build_leg_price_proofs(midpoint_strike, chain))
    assert midpoint_proof.input_source == "MIDPOINT"
    assert midpoint_proof.executable_rr_available is False


def test_spread_value_proof_true_spread_availability_vs_fallback():
    builder = DecisionTruthProofBuilder()
    chain = _chain()
    strike = StrikeSelectionResult(
        "bull_call_spread",
        chain.expiry,
        [
            OptionLeg("NIFTY", chain.expiry, 24100, OptionType.CE, TransactionType.BUY, 50, 92),
            OptionLeg("NIFTY", chain.expiry, 24200, OptionType.CE, TransactionType.SELL, 50, 55),
        ],
        80,
        80,
        "",
    )
    leg_proofs = builder.build_leg_price_proofs(strike, chain)
    proof = builder.build_spread_value_proof(leg_proofs=leg_proofs)
    assert proof.true_liquidation_value_available is True
    assert proof.value_source == "TRUE_LONG_BID_SHORT_ASK_PROOF_AVAILABLE"

    fallback = builder.build_spread_value_proof({"entry_spread_value": 100, "current_spread_value": 55})
    assert fallback.value_source == "ENTRY_CURRENT_SPREAD_FIELDS"
    assert fallback.spread_loss_pct == 45


def test_backtest_mode_proof_index_proxy_warning_visible():
    builder = DecisionTruthProofBuilder()
    proof = builder.build_backtest_mode_proof({"mode": "INDEX_PROXY_BACKTEST", "warning": "Index-proxy P&L only"})
    assert proof.mode == "INDEX_PROXY_BACKTEST"
    assert proof.exact_option_premium_used is False
    assert "proxy" in proof.warning.lower()
    assert "not exact" in proof.missing_data_impact.lower() or "proxy" in proof.missing_data_impact.lower()


def test_strategy_decision_truth_is_attached_without_changing_decision_status():
    builder = DecisionTruthProofBuilder()
    chain = _chain()
    strike = StrikeSelectionResult(
        "bull_call_spread",
        chain.expiry,
        [
            OptionLeg("NIFTY", chain.expiry, 24100, OptionType.CE, TransactionType.BUY, 50, 91),
            OptionLeg("NIFTY", chain.expiry, 24200, OptionType.CE, TransactionType.SELL, 50, 57),
        ],
        80,
        80,
        "",
    )
    regime = RegimeSnapshot(datetime.now(), MarketRegime.TREND_UP, 80, 80, 10, 30, 20, [])
    rr = RiskRewardResult(1000, 500, 2.0, [], 0.52, 100.0, True, "ok")
    decision = StrategyDecision(datetime.now(), DecisionStatus.APPROVED, "NIFTY", "bull_call_spread", 82, regime, [], strike, rr, None, ["approved"])
    profiler = DecisionLatencyProfiler("DEC-1", "NIFTY", "PAPER")
    truth = builder.build_strategy_decision_truth(decision=decision, mode=TradingMode.PAPER, chain=chain, latency_summary=profiler.finish())
    assert decision.status == DecisionStatus.APPROVED
    assert truth.selected_strategy == "bull_call_spread"
    assert truth.final_decision == "APPROVED"
    assert truth.rr_input_source in {"MIDPOINT", "LTP", "UNKNOWN", "EXECUTABLE_BID_ASK"}
