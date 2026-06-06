from optionedge_ai.logging_store.log_router import LogRouter
from optionedge_ai.unified_truth.unified_schema_truth import UnifiedSchemaContractRegistry
from optionedge_ai.unified_truth.unified_truth_read import UnifiedTruthCentralReadMode
from optionedge_ai.unified_truth.unified_truth_enforcement import DEFAULT_PRE_ORDER_REQUIRED_LAYERS


def test_schema_registry_canonicalizes_option_aliases_without_dummy_data():
    registry = UnifiedSchemaContractRegistry()
    row, result = registry.canonicalize_record(
        "option_chain",
        {
            "decision_id": "D1",
            "trade_id": "NO_TRADE",
            "snapshot_id": "S1",
            "symbol": "BANKNIFTY",
            "expiry_date": "2026-05-28",
            "strike_price": 55100,
            "oi_change_percent": 12.5,
            "ce_iv": 66.7,
        },
    )
    assert row["instrument"] == "BANKNIFTY"
    assert row["expiry"] == "2026-05-28"
    assert row["strike"] == 55100
    assert row["oi_change_pct"] == 12.5
    assert row["call_iv"] == 66.7
    assert row["schema_contract_status"] == "SCHEMA_CONTRACT_VALID"
    assert result.contract_status == "SCHEMA_CONTRACT_VALID"
    assert row["fake_dummy_data"] is False


def test_schema_registry_marks_missing_canonical_required_fields():
    registry = UnifiedSchemaContractRegistry()
    row, result = registry.canonicalize_record(
        "option_chain",
        {"decision_id": "D1", "trade_id": "NO_TRADE", "snapshot_id": "S1", "symbol": "BANKNIFTY"},
    )
    assert row["schema_contract_status"] == "SCHEMA_CONTRACT_INVALID"
    assert "expiry" in row["schema_missing_required_fields"]
    assert "strike" in row["schema_missing_required_fields"]
    assert result.contract_action == "NO_TRADE"


def test_log_router_publishes_schema_contract_rows(tmp_path):
    router = LogRouter("CSV", str(tmp_path / "logs"))
    router.log("option_chain", {"decision_id": "D1", "snapshot_id": "S1", "symbol": "NIFTY", "expiry_date": "2026-05-28", "strike_price": 25000, "oi_change_percent": 4.2})
    schema_files = list((tmp_path / "logs" / "unified_schema_contract_truth").glob("*.csv"))
    assert schema_files, "schema contract mirror CSV must be written"
    text = schema_files[0].read_text()
    assert "SCHEMA_CONTRACT_VALID" in text
    assert "oi_change_percent->oi_change_pct" in text


def test_central_read_and_hard_enforcement_include_schema_contract_layer():
    assert "SCHEMA_CONTRACT_TRUTH" in DEFAULT_PRE_ORDER_REQUIRED_LAYERS
    reader = UnifiedTruthCentralReadMode()
    rows = reader.build_read_rows({"unified_schema_contract_truth": [{"truth_id": "T1", "truth_layer": "SCHEMA_CONTRACT_TRUTH", "status": "SCHEMA_CONTRACT_VALID", "score": 100, "action": "ALLOW"}], "unified_data_truth": [{"truth_id": "T1", "global_status": "APPROVED"}]}, truth_id="T1")
    layer_names = {r.get("truth_layer") for r in rows["unified_central_read_layers"]}
    assert "SCHEMA_CONTRACT_TRUTH" in layer_names
