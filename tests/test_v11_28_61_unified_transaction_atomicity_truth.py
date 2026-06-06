from pathlib import Path

from optionedge_ai.logging_store.log_router import LogRouter
from optionedge_ai.unified_truth.unified_transaction_truth import UnifiedTransactionAtomicityAuthority, TRANSACTION_TRUTH_LAYER
from optionedge_ai.unified_truth.unified_truth_hub import UnifiedTruthHub, CRITICAL_LAYERS
from optionedge_ai.unified_truth.unified_truth_enforcement import DEFAULT_PRE_ORDER_REQUIRED_LAYERS, BLOCK_STATUSES


class DummyDecision:
    schema_version = "test"
    decision_id = "DEC-TX-1"
    trade_id = "TRD-TX-1"
    market_snapshot_id = "SNAP-TX-1"
    option_chain_snapshot_id = "OC-TX-1"
    instrument = "NIFTY"
    execution_plan = object()


def test_transaction_authority_marks_out_of_sequence_recovery_required(tmp_path: Path):
    authority = UnifiedTransactionAtomicityAuthority(state_path=str(tmp_path / "ledger.json"))
    row = authority.stamp_record("executions", {"decision_id": "D1", "trade_id": "T1", "snapshot_id": "S1", "instrument": "NIFTY", "status": "ORDER_SENT"})
    assert row["truth_layer"] == TRANSACTION_TRUTH_LAYER
    assert row["transaction_phase"] == "ORDER_SENT"
    assert row["transaction_status"] in {"PARTIAL_TRANSACTION", "RECOVERY_REQUIRED"}
    assert row["transaction_recovery_required"] is True
    assert "DECISION_SNAPSHOT_FROZEN" in row["transaction_missing_sequence"]


def test_transaction_authority_approves_pre_order_sequence(tmp_path: Path):
    authority = UnifiedTransactionAtomicityAuthority(state_path=str(tmp_path / "ledger.json"))
    base = {"decision_id": "D2", "trade_id": "T2", "snapshot_id": "S2", "instrument": "BANKNIFTY"}
    authority.stamp_record("decisions", {**base, "status": "APPROVED"})
    authority.stamp_record("risk", {**base, "status": "APPROVED"})
    authority.stamp_record("order_plan", {**base, "status": "EXECUTION_INTENT_CREATED"})
    row = authority.stamp_record("governance_audit", {**base, "status": "PRE_ORDER_AUDIT_WRITTEN"})
    assert row["transaction_status"] == "PRE_ORDER_ATOMICITY_READY"
    assert row["transaction_action"] == "ALLOW"
    assert row["transaction_recovery_required"] is False


def test_unified_hub_and_hard_enforcement_include_transaction_layer():
    assert "TRANSACTION_ATOMICITY_TRUTH" in CRITICAL_LAYERS
    assert "TRANSACTION_ATOMICITY_TRUTH" in DEFAULT_PRE_ORDER_REQUIRED_LAYERS
    assert "PARTIAL_TRANSACTION" in BLOCK_STATUSES
    rows = UnifiedTruthHub().build_truth_rows(decision=DummyDecision(), stage="PRE_ORDER_HARD_ENFORCEMENT", execution_record={"status": "PRE_ORDER_PENDING"})
    layer_names = {row.get("layer") for _category, row in rows}
    categories = {category for category, _row in rows}
    assert "TRANSACTION_ATOMICITY_TRUTH" in layer_names
    assert "unified_transaction_atomicity_truth" in categories


def test_log_router_publishes_transaction_mirrors(tmp_path: Path):
    router = LogRouter("CSV", str(tmp_path))
    router.log("executions", {"decision_id": "D3", "trade_id": "T3", "snapshot_id": "S3", "instrument": "NIFTY", "status": "ORDER_SENT"})
    assert list((tmp_path / "executions").glob("executions_*.csv"))
    assert list((tmp_path / "unified_transaction_atomicity_truth").glob("unified_transaction_atomicity_truth_*.csv"))
    assert list((tmp_path / "unified_transaction_atomicity_violations").glob("unified_transaction_atomicity_violations_*.csv"))
