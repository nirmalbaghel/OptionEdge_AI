from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from optionedge_ai.logging_store.log_router import LogRouter
from optionedge_ai.unified_truth import UnifiedManualOverrideTruthAuthority, UnifiedTruthHub
from optionedge_ai.unified_truth.unified_manual_override_truth import MANUAL_OVERRIDE_TRUTH_LAYER
from optionedge_ai.unified_truth.unified_truth_enforcement import DEFAULT_PRE_ORDER_REQUIRED_LAYERS, ALLOW_STATUSES, BLOCK_STATUSES
from optionedge_ai.unified_truth.unified_truth_read import LAYER_TO_UNIFIED_CATEGORY, LAYER_TO_PUBLISHED_CATEGORY, CRITICAL_READ_LAYERS


def test_manual_override_authority_records_complete_mobile_confirmation():
    auth = UnifiedManualOverrideTruthAuthority()
    result = auth.evaluate_record(
        "mobile_confirmation",
        {
            "instrument": "BANKNIFTY",
            "decision_id": "D-MAN-1",
            "trade_id": "TRD-1",
            "override_action": "APPROVED",
            "override_actor": "Nirmal",
            "override_channel": "MOBILE",
            "override_reason": "Manual confirmation after reviewing setup",
            "before_state": "AWAITING_CONFIRMATION",
            "after_state": "CONFIRMED",
        },
    )
    assert result.truth_layer == MANUAL_OVERRIDE_TRUTH_LAYER
    assert result.manual_override_status == "MANUAL_OVERRIDE_RECORDED"
    assert result.manual_override_action == "ALLOW_IF_OTHER_GATES_PASS"
    assert result.override_actor == "Nirmal"
    assert result.affected_trade_id == "TRD-1"


def test_manual_override_authority_blocks_missing_reason_or_actor_for_active_override():
    auth = UnifiedManualOverrideTruthAuthority()
    result = auth.evaluate_record("manual_override", {"instrument": "NIFTY", "override_action": "APPROVED"})
    assert result.manual_override_status == "MANUAL_OVERRIDE_EVIDENCE_MISSING"
    assert result.manual_override_action == "NO_TRADE"
    assert "override_actor" in result.manual_override_reason
    assert "override_reason" in result.manual_override_reason


def test_log_router_publishes_manual_override_mirrors(tmp_path: Path):
    log = LogRouter("CSV", str(tmp_path))
    log.log("mobile_confirmation", {"decision_id": "D-MAN-2", "snapshot_id": "S-MAN-2", "trade_id": "TRD-2", "instrument": "BANKNIFTY", "override_action": "APPROVED", "override_actor": "Nirmal", "override_reason": "Confirm after app review", "before_state": "PENDING", "after_state": "APPROVED"})
    assert list((tmp_path / "unified_manual_override_truth").glob("*.csv"))
    text = list((tmp_path / "unified_manual_override_truth").glob("*.csv"))[0].read_text(encoding="utf-8")
    assert "MANUAL_OVERRIDE_RECORDED" in text
    assert "MOR-" in text


def test_hub_and_read_enforcement_include_manual_override_truth():
    decision = SimpleNamespace(
        schema_version="test",
        decision_id="D-MAN-HUB",
        trade_id="NO_TRADE",
        market_snapshot_id="MS-MAN-1",
        option_chain_snapshot_id="OC-MAN-1",
        instrument="NIFTY",
        chart_snapshot=SimpleNamespace(metadata={}),
        execution_plan=None,
        selected_strategy="bull_call_spread",
        reasons=["test"],
        final_score=90,
    )
    rows = UnifiedTruthHub().build_truth_rows(decision=decision, stage="UNIT_TEST")
    layer = next(row for _cat, row in rows if row.get("layer") == "MANUAL_OVERRIDE_TRUTH")
    assert layer["status"] == "MANUAL_OVERRIDE_NOT_APPLICABLE"
    assert "MANUAL_OVERRIDE_TRUTH" in DEFAULT_PRE_ORDER_REQUIRED_LAYERS
    assert "MANUAL_OVERRIDE_NOT_APPLICABLE" in ALLOW_STATUSES
    assert "MANUAL_OVERRIDE_EVIDENCE_MISSING" in BLOCK_STATUSES
    assert LAYER_TO_UNIFIED_CATEGORY["MANUAL_OVERRIDE_TRUTH"] == "unified_manual_override_truth"
    assert LAYER_TO_PUBLISHED_CATEGORY["MANUAL_OVERRIDE_TRUTH"] == "unified_published_manual_override_truth"
    assert "MANUAL_OVERRIDE_TRUTH" in CRITICAL_READ_LAYERS
