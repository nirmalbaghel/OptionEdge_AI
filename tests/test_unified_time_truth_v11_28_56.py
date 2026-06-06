from __future__ import annotations

from datetime import datetime, timedelta, timezone

from optionedge_ai.logging_store.log_router import LogRouter
from optionedge_ai.unified_truth import UnifiedTimeAuthority, UnifiedTruthHardEnforcer, UnifiedTruthHub


class DummyStatus:
    value = "NO_TRADE"


class DummyDecision:
    schema_version = "test"
    decision_id = "DEC-1"
    trade_id = "NO_TRADE"
    market_snapshot_id = "SNAP-1"
    option_chain_snapshot_id = "OC-1"
    instrument = "NIFTY"
    status = DummyStatus()
    selected_strategy = "NO_TRADE"
    final_score = 0
    execution_plan = None
    reasons = ["test"]
    primary_reject_reason = "test"


class MemoryStore:
    def __init__(self):
        self.rows = []
    def append(self, category, record):
        self.rows.append((category, record))
        return category


def test_unified_time_authority_stamps_exchange_time_fields():
    authority = UnifiedTimeAuthority()
    stamped = authority.stamp_record("decision_summary", {"decision_id": "D1", "timestamp": datetime.now(timezone.utc).isoformat()})
    assert stamped["time_authority"] == "UNIFIED_TIME_AUTHORITY"
    assert stamped["exchange_timezone"] == "Asia/Kolkata"
    assert stamped["unified_timestamp_utc"]
    assert stamped["unified_timestamp_local"]
    assert stamped["business_date"]
    assert stamped["clock_drift_status"] in {"IN_SYNC", "CLOCK_DRIFT_WARNING"}


def test_unified_time_authority_flags_stale_event_time():
    authority = UnifiedTimeAuthority()
    old = datetime.now(timezone.utc) - timedelta(minutes=5)
    snap = authority.snapshot({"exchange_timestamp": old.isoformat()})
    assert snap.action == "WAIT"
    assert snap.freshness_status == "STALE_EVENT_TIME"


def test_log_router_stamps_unified_time_before_central_publish(tmp_path):
    router = LogRouter("CSV", str(tmp_path))
    mem = MemoryStore()
    router.store = mem
    router.log("decision_summary", {"decision_id": "D1", "instrument": "NIFTY", "snapshot_id": "S1", "timestamp": datetime.now(timezone.utc).isoformat()})
    first = mem.rows[0][1]
    assert first["time_authority"] == "UNIFIED_TIME_AUTHORITY"
    assert first["unified_timestamp_utc"]
    assert first["truth_id"].startswith("UTH-")
    assert any(category == "unified_central_publish_records" for category, _ in mem.rows)


def test_hub_and_hard_enforcer_include_time_clock_truth():
    hub = UnifiedTruthHub()
    rows = hub.build_truth_rows(decision=DummyDecision(), stage="UNIT")
    layers = [row.get("layer") for category, row in rows if category == "unified_truth_layers"]
    assert "TIME_CLOCK_TRUTH" in layers
    enforcer = UnifiedTruthHardEnforcer(hub=hub)
    result, layer_rows = enforcer.evaluate_pre_order(decision=DummyDecision(), stage="UNIT")
    assert "TIME_CLOCK_TRUTH" in result.required_layers
    assert any(r.get("truth_layer") == "TIME_CLOCK_TRUTH" for r in layer_rows)
