from pathlib import Path

from optionedge_ai.unified_truth.unified_idempotency_truth import UnifiedIdempotencyDedupAuthority
from optionedge_ai.logging_store.log_router import LogRouter


def test_idempotency_authority_blocks_duplicate_execution_intent(tmp_path):
    auth = UnifiedIdempotencyDedupAuthority(state_path=tmp_path / "ledger.json")
    row = {
        "instrument": "BANKNIFTY",
        "decision_id": "DEC-1",
        "trade_id": "TRD-1",
        "order_id": "ORD-1",
        "strategy": "bull_call_spread",
        "quantity": 30,
    }
    first = auth.stamp_record("executions", row)
    second = auth.stamp_record("executions", row)
    assert first["dedupe_status"] == "IDEMPOTENCY_UNIQUE"
    assert second["dedupe_status"] == "DUPLICATE_INTENT_BLOCK_REQUIRED"
    assert second["dedupe_action"] == "BLOCK_EXECUTION_DUPLICATE"
    assert second["idempotency_key"] == first["idempotency_key"]


def test_idempotency_authority_marks_duplicate_alert_visible_only(tmp_path):
    auth = UnifiedIdempotencyDedupAuthority(state_path=tmp_path / "ledger.json")
    row = {"instrument": "NIFTY", "decision_id": "DEC-2", "alert_id": "ALERT-1", "message": "Trade entered"}
    first = auth.stamp_record("telegram_delivery", row)
    second = auth.stamp_record("telegram_delivery", row)
    assert first["dedupe_status"] == "IDEMPOTENCY_UNIQUE"
    assert second["dedupe_status"] == "DUPLICATE_VISIBLE_ONLY"
    assert second["dedupe_action"] == "DEDUPLICATE_FOR_DASHBOARD_REPORT_ALERT"


def test_log_router_publishes_idempotency_truth(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    router = LogRouter("CSV", str(tmp_path / "logs"))
    row = {
        "instrument": "BANKNIFTY",
        "decision_id": "DEC-60",
        "trade_id": "TRD-60",
        "order_id": "ORD-60",
        "snapshot_id": "SNAP-60",
        "status": "APPROVED",
    }
    router.log("executions", row)
    router.log("executions", row)
    idempotency_files = list((tmp_path / "logs" / "unified_idempotency_dedup_truth").glob("*.csv"))
    violations = list((tmp_path / "logs" / "unified_idempotency_dedup_violations").glob("*.csv"))
    assert idempotency_files, "LogRouter must publish central idempotency truth rows"
    assert violations, "duplicate execution intent must publish a violation row"
    text = "\n".join(v.read_text(encoding="utf-8") for v in violations)
    assert "DUPLICATE_INTENT_BLOCK_REQUIRED" in text
    assert "BLOCK_EXECUTION_DUPLICATE" in text
