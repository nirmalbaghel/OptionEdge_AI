from datetime import date

from optionedge_ai.data.expiry_universe_truth import build_expiry_universe_truth
from optionedge_ai.data.live_snapshot_provider import LiveSnapshotProvider
from optionedge_ai.realtime_dashboard.dashboard_truth_consistency import DashboardTruthConsistencyAdapter
from optionedge_ai.validation.market_day_validation_summary import summarize_market_day_records


class _Settings:
    def __init__(self, values=None):
        self.values = dict(values or {})
    def get(self, key, default=None):
        return self.values.get(key, default)


def test_provider_expiry_universe_uses_real_instrument_master_without_fake_expiries():
    provider = LiveSnapshotProvider(_Settings())
    records = [
        {"tradingsymbol": "NIFTY26JUN24000CE", "name": "NIFTY", "expiry": date(2026, 6, 4)},
        {"tradingsymbol": "NIFTY26JUN24100PE", "name": "NIFTY", "expiry": date(2026, 6, 11)},
        {"tradingsymbol": "NIFTY26JUN24200CE", "name": "NIFTY", "expiry": date(2026, 6, 25)},
        {"tradingsymbol": "BANKNIFTY26JUN52000CE", "name": "BANKNIFTY", "expiry": date(2026, 6, 4)},
    ]
    expiries = provider._expiry_universe(records, "NIFTY")
    assert expiries == ["2026-06-04", "2026-06-11", "2026-06-25"]
    truth = build_expiry_universe_truth("NIFTY", expiries[0], expiries)
    assert truth.expiry_universe_status == "COMPLETE"
    assert truth.next_weekly == "2026-06-11"
    assert truth.monthly_expiry == "2026-06-25"


def test_dashboard_truth_context_data_date_prefers_context_freshness_truth_field():
    row = DashboardTruthConsistencyAdapter.normalize_record({
        "decision_truth": {"decision_id": "D1", "symbol": "NIFTY", "trading_reason_code": "DATA_UNSAFE_BID_ASK_DEPTH_MISSING"},
        "scan_health_truth": {"decision_id": "D1", "sla_status": "BREACHED", "timeout_breach_source": "ELAPSED"},
        "context_freshness_truth": {
            "freshness_status": "PREVIOUS_AVAILABLE_ARCHIVE",
            "context_data_date": "2026-06-01",
            "market_date": "2026-06-02",
            "is_intraday_live": False,
        },
    })
    assert row["context_data_date"] == "2026-06-01"
    assert row["market_date"] == "2026-06-02"
    assert row["external_context_freshness_status"] == "PREVIOUS_AVAILABLE_ARCHIVE"


def test_runtime_evidence_summary_counts_raw_selected_strategy_none_even_when_display_safe():
    summary = summarize_market_day_records([
        {
            "decision_id": "D2",
            "decision_reason_code": "DATA_UNSAFE_BID_ASK_DEPTH_MISSING",
            "sla_status": "BREACHED",
            "selected_strategy": None,
            "selected_strategy_display": "Blocked before strategy selection",
            "risk_evaluation_status": "NOT_EVALUATED",
            "capital_available": 0.0,
        }
    ])
    assert summary["selected_strategy_none_count"] == 1
    assert summary["risk_not_evaluated_zero_capital_count"] == 1
    assert summary["data_unsafe_count"] == 1
