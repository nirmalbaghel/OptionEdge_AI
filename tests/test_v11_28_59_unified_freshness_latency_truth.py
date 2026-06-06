from datetime import datetime, timedelta, timezone

from optionedge_ai.logging_store.log_router import LogRouter
from optionedge_ai.unified_truth import UnifiedFreshnessLatencyAuthority, UnifiedTruthHardEnforcer, UnifiedTruthHub
from optionedge_ai.unified_truth.unified_truth_enforcement import DEFAULT_PRE_ORDER_REQUIRED_LAYERS


class Decision:
    instrument = "NIFTY"
    decision_id = "DEC-FRESH-1"
    trade_id = "TRD-FRESH-1"
    schema_version = "TEST"
    execution_plan = object()
    metadata = {
        "spot": 25000,
        "market_session": "REGULAR_SESSION",
        "mtf_alignment": "BULLISH",
        "strategy": "bull_call_spread",
        "signal": "TEST_SIGNAL",
        "option_chain_status": "LIVE_FULL",
        "observed_strike_rows": 21,
        "data_truth_status": "LIVE_FULL",
        "approved": True,
    }
    reasons = ["test"]


def test_freshness_authority_blocks_stale_quote():
    authority = UnifiedFreshnessLatencyAuthority()
    stale_ts = (datetime.now(timezone.utc) - timedelta(seconds=30)).isoformat()
    result = authority.evaluate("option_quotes", {"instrument": "NIFTY", "quote_timestamp": stale_ts, "truth_id": "UTH-X"})
    assert result.freshness_status == "FRESHNESS_STALE"
    assert result.freshness_action == "NO_TRADE"
    assert "quote" in result.freshness_components_stale


def test_log_router_publishes_freshness_latency_mirrors(tmp_path):
    router = LogRouter("CSV", str(tmp_path / "logs"))
    now = datetime.now(timezone.utc).isoformat()
    router.log("option_quotes", {"instrument": "NIFTY", "decision_id": "D1", "trade_id": "T1", "quote_timestamp": now, "ltp": 101.5})
    files = list((tmp_path / "logs" / "unified_freshness_latency_truth").glob("*.csv"))
    assert files, "freshness truth mirror must be written"
    text = files[0].read_text()
    assert "FRESHNESS_OK" in text
    assert "quote_age_ms" in text


def test_hard_enforcement_requires_freshness_latency_truth():
    assert "FRESHNESS_LATENCY_TRUTH" in DEFAULT_PRE_ORDER_REQUIRED_LAYERS
    hub = UnifiedTruthHub()
    rows = hub.build_truth_rows(decision=Decision(), stage="PRE_ORDER_HARD_ENFORCEMENT", data_truth={"approved": True, "data_truth_score": 100}, mode="PAPER")
    layers = {r.get("layer"): r for c, r in rows if c == "unified_truth_layers"}
    assert "FRESHNESS_LATENCY_TRUTH" in layers
    assert layers["FRESHNESS_LATENCY_TRUTH"]["action"] in {"ALLOW", "WAIT", "NO_TRADE"}
    result, _ = UnifiedTruthHardEnforcer(hub=hub).evaluate_pre_order(decision=Decision(), data_truth={"approved": True, "data_truth_score": 100}, mode="PAPER")
    assert result.truth_id
