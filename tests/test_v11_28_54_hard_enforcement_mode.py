from __future__ import annotations

from types import SimpleNamespace

from optionedge_ai.unified_truth import UnifiedTruthHardEnforcer, UnifiedTruthHub


class DataTruthStub:
    approved = True
    data_truth_score = 96.0
    reliability = "LIVE_FULL"
    reason = "Live data truth approved"
    reasons = ["Live data truth approved"]
    diagnostics = {"option_chain_status": "LIVE_FULL", "observed_strike_rows": 19, "pcr": 0.92, "max_pain": 55100, "atm_iv": 42.1}


def _decision(option_chain_status="LIVE_FULL", rows=19):
    plan = SimpleNamespace(mode="PAPER", legs=[SimpleNamespace(tradingsymbol="BANKNIFTY26MAY55100CE", instrument_token=12345, lot_size=15)])
    return SimpleNamespace(
        schema_version="test",
        decision_id="DEC-HARD-1",
        market_snapshot_id="MS-HARD-1",
        option_chain_snapshot_id="OC-HARD-1" if option_chain_status == "LIVE_FULL" else "",
        instrument="BANKNIFTY",
        execution_plan=plan,
        selected_strategy="bull_call_spread",
        final_score=92,
        reasons=["approved setup"],
        primary_reject_reason="",
        human_explanation="All pre-order checks passed.",
        chart_snapshot=SimpleNamespace(
            final_direction="BULLISH",
            chart_score=91,
            metadata={
                "spot_price": 55100,
                "market_session": "OPEN",
                "mtf_alignment": "BULLISH",
                "timeframes": "1m,3m,5m,15m,30m",
                "market_prediction": {"direction": "BULLISH", "confidence": 0.84, "model_version": "TEST"},
                "unified_option_chain_data_truth": {
                    "data_status": option_chain_status,
                    "observed_strike_rows": rows,
                    "pcr": 0.92,
                    "max_pain": 55100,
                    "atm_iv": 42.1,
                    "source": "TEST_LIVE_CHAIN",
                },
            },
        ),
    )


def test_hard_enforcement_allows_only_when_required_central_truth_is_live_full():
    enforcer = UnifiedTruthHardEnforcer(hub=UnifiedTruthHub())
    result, layer_rows = enforcer.evaluate_pre_order(
        decision=_decision(),
        data_truth=DataTruthStub(),
        capital_decision={"approved": True, "status": "APPROVED", "available_capital": 200000},
        stage="PRE_ORDER_HARD_ENFORCEMENT",
        mode="PAPER",
    )
    assert result.approved is True
    assert result.status == "APPROVED"
    assert result.action == "ALLOW"
    assert result.fake_dummy_data is False
    assert layer_rows
    required = [r for r in layer_rows if r["required"]]
    assert required
    assert all(r["enforcement_status"] == "PASSED" for r in required)


def test_hard_enforcement_blocks_execution_when_option_chain_truth_is_partial():
    enforcer = UnifiedTruthHardEnforcer(hub=UnifiedTruthHub())
    result, layer_rows = enforcer.evaluate_pre_order(
        decision=_decision(option_chain_status="LIVE_PARTIAL", rows=2),
        data_truth=DataTruthStub(),
        capital_decision={"approved": True, "status": "APPROVED", "available_capital": 200000},
        stage="PRE_ORDER_HARD_ENFORCEMENT",
        mode="LIVE",
    )
    assert result.approved is False
    assert result.action == "NO_TRADE"
    assert "OPTION_CHAIN_DATA_TRUTH" in result.blocked_layers
    option_row = [r for r in layer_rows if r["truth_layer"] == "OPTION_CHAIN_DATA_TRUTH"][0]
    assert option_row["enforcement_status"] == "BLOCKED"
    assert "must not be privately reconstructed" in option_row["no_silent_fallback_policy"]
