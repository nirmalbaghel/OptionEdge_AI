from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from optionedge_ai.logging_store.log_router import LogRouter
from optionedge_ai.unified_truth import UnifiedModelFeatureTruthAuthority, UnifiedTruthHub
from optionedge_ai.unified_truth.unified_truth_enforcement import DEFAULT_PRE_ORDER_REQUIRED_LAYERS
from optionedge_ai.unified_truth.unified_truth_read import LAYER_TO_UNIFIED_CATEGORY, LAYER_TO_PUBLISHED_CATEGORY, CRITICAL_READ_LAYERS


def test_model_feature_authority_preserves_replay_contract_for_ai_prediction():
    auth = UnifiedModelFeatureTruthAuthority()
    result = auth.evaluate_record(
        "market_prediction",
        {
            "instrument": "NIFTY",
            "model_version": "regime-ai-v3",
            "feature_snapshot_id": "FS-001",
            "input_data_quality": "LIVE_FULL",
            "prediction_confidence": 0.81,
            "prediction_reason": "MTF trend and option-chain context aligned",
            "model_staleness": "FRESH",
            "model_drift_status": "OK",
        },
    )
    assert result.truth_layer == "MODEL_FEATURE_TRUTH"
    assert result.model_feature_status == "MODEL_FEATURE_READY"
    assert result.model_feature_action == "ALLOW_IF_OTHER_GATES_PASS"
    assert result.replay_ready is True
    assert result.prediction_confidence == 81.0


def test_model_feature_authority_blocks_unreplayable_ai_prediction():
    auth = UnifiedModelFeatureTruthAuthority()
    result = auth.evaluate_record("market_prediction", {"instrument": "NIFTY", "prediction_confidence": 0.62})
    assert result.model_feature_status == "MODEL_FEATURE_MISSING"
    assert result.model_feature_action == "NO_TRADE"
    assert "model_version" in result.model_feature_reason
    assert "feature_snapshot_id" in result.model_feature_reason


def test_log_router_publishes_model_feature_mirrors(tmp_path: Path):
    log = LogRouter("CSV", str(tmp_path))
    log.log(
        "market_prediction",
        {
            "decision_id": "D-MODEL-1",
            "snapshot_id": "S-MODEL-1",
            "instrument": "BANKNIFTY",
            "model_version": "direction-ai-v1",
            "feature_snapshot_id": "FS-BN-1",
            "input_data_quality": "LIVE_FULL",
            "prediction_confidence": 87,
            "prediction_reason": "OI and MTF context aligned",
            "model_staleness": "FRESH",
        },
    )
    assert list((tmp_path / "unified_model_feature_truth").glob("*.csv"))
    assert list((tmp_path / "unified_model_feature_status").glob("*.csv"))


def test_hub_exposes_model_feature_layer_and_hard_gate_contract():
    chart = SimpleNamespace(
        metadata={
            "market_prediction": {
                "model_version": "regime-ai-v3",
                "feature_snapshot_id": "FS-DECISION",
                "input_quality": "LIVE_FULL",
                "confidence": 0.79,
                "reason": "Volatility and direction context aligned",
                "model_staleness": "FRESH",
                "direction": "BULLISH",
            }
        }
    )
    decision = SimpleNamespace(
        schema_version="test",
        decision_id="D-MODEL-HUB",
        trade_id="NO_TRADE",
        market_snapshot_id="MS-1",
        option_chain_snapshot_id="OC-1",
        instrument="NIFTY",
        chart_snapshot=chart,
        execution_plan=None,
        selected_strategy="bull_call_spread",
        reasons=["test"],
        final_score=90,
    )
    rows = UnifiedTruthHub().build_truth_rows(decision=decision, stage="UNIT_TEST")
    layer = next(row for _cat, row in rows if row.get("layer") == "MODEL_FEATURE_TRUTH")
    assert layer["status"] == "LIVE_FULL"
    assert layer["diagnostics.model_version"] == "regime-ai-v3"
    assert layer["diagnostics.feature_snapshot_id"] == "FS-DECISION"
    assert layer["diagnostics.replay_ready"] is True
    assert "MODEL_FEATURE_TRUTH" in DEFAULT_PRE_ORDER_REQUIRED_LAYERS
    assert LAYER_TO_UNIFIED_CATEGORY["MODEL_FEATURE_TRUTH"] == "unified_model_feature_truth"
    assert LAYER_TO_PUBLISHED_CATEGORY["MODEL_FEATURE_TRUTH"] == "unified_published_model_feature_truth"
    assert "MODEL_FEATURE_TRUTH" in CRITICAL_READ_LAYERS
