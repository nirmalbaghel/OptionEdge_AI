from types import SimpleNamespace

from optionedge_ai.unified_truth import UnifiedTruthHub


def test_full_unified_truth_layers_are_published_with_one_truth_id():
    decision = SimpleNamespace(
        schema_version="test",
        decision_id="DEC-1",
        market_snapshot_id="MS-1",
        option_chain_snapshot_id="OC-1",
        instrument="BANKNIFTY",
        selected_strategy="bull_call_spread",
        final_score=91,
        reasons=["test reason"],
        chart_snapshot=SimpleNamespace(
            final_direction="BULLISH",
            chart_score=88,
            metadata={
                "spot_price": 55100,
                "market_session": "OPEN",
                "mtf_alignment": "BULLISH",
                "timeframes": "1m,3m,5m,15m,30m",
                "market_prediction": {"direction": "BULLISH", "confidence": 0.82, "model_version": "TEST"},
                "unified_option_chain_data_truth": {
                    "data_status": "LIVE_FULL",
                    "observed_strike_rows": 19,
                    "pcr": 0.92,
                    "max_pain": 55100,
                    "atm_iv": 42.1,
                    "source": "TEST_LIVE_CHAIN",
                },
            },
        ),
    )
    rows = UnifiedTruthHub().build_truth_rows(decision=decision, stage="TEST")
    layers = [row for cat, row in rows if cat == "unified_truth_layers"]
    layer_names = {row["layer"] for row in layers}
    required = {
        "INSTRUMENT_MASTER_TRUTH",
        "MARKET_SESSION_TRUTH",
        "CANDLE_MTF_TRUTH",
        "MARKET_DATA_TRUTH",
        "OPTION_CHAIN_DATA_TRUTH",
        "STRATEGY_SIGNAL_TRUTH",
        "AI_PREDICTION_TRUTH",
        "DECISION_EXPLANATION_TRUTH",
        "RISK_CAPITAL_TRUTH",
        "BROKER_POSITION_TRUTH",
        "EXECUTION_LIFECYCLE_TRUTH",
        "PNL_TRUTH",
        "ALERT_EVENT_TRUTH",
        "REPORT_EXCEL_TRUTH",
        "CONFIG_RUNTIME_TRUTH",
        "AUDIT_REPLAY_TRUTH",
        "COMMON_DATA_QUALITY_GATE",
    }
    assert required.issubset(layer_names)
    truth_ids = {row["truth_id"] for _cat, row in rows if "truth_id" in row}
    assert len(truth_ids) == 1


def test_unified_truth_blocks_execution_when_plan_has_no_option_chain_truth():
    plan = SimpleNamespace(mode="LIVE", legs=[SimpleNamespace(tradingsymbol="BANKNIFTY26MAY55100CE", lot_size=15)])
    decision = SimpleNamespace(
        schema_version="test",
        decision_id="DEC-2",
        market_snapshot_id="MS-2",
        option_chain_snapshot_id="",
        instrument="BANKNIFTY",
        execution_plan=plan,
        selected_strategy="bull_call_spread",
        reasons=["planned trade"],
        chart_snapshot=SimpleNamespace(final_direction="BULLISH", chart_score=90, metadata={"spot_price": 55100, "market_session": "OPEN"}),
    )
    rows = UnifiedTruthHub().build_truth_rows(decision=decision, stage="PRE_EXECUTION")
    summary = [row for cat, row in rows if cat == "unified_data_truth"][0]
    assert summary["gate_approved"] is False
    assert summary["gate_action"] == "NO_TRADE"
    assert "OPTION_CHAIN_DATA_TRUTH" in summary["gate_reason"]
