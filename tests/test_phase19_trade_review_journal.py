from __future__ import annotations

from pathlib import Path

from optionedge_ai.realtime_dashboard.data_service import RealtimeDashboardDataService
from optionedge_ai.realtime_dashboard.page_api import get_dashboard_page_api_definition
from optionedge_ai.realtime_dashboard.page_registry import get_page_definition, render_dashboard_page
from optionedge_ai.realtime_dashboard.trade_review_journal import (
    build_trade_review_journal,
    classify_improvement_action,
    classify_loss_reason,
)
from optionedge_ai.realtime_dashboard.unified_cockpit import DRILLDOWN_LINKS


def _closed(**overrides):
    row = {
        "trade_id": "T1",
        "decision_id": "D1",
        "symbol": "NIFTY",
        "mode": "PAPER",
        "strategy": "bull_call_spread",
        "status": "CLOSED",
        "entry_time": "2026-06-04T09:25:00",
        "exit_time": "2026-06-04T10:15:00",
        "entry_spread_value": 40,
        "exit_spread_value": 25,
        "gross_pnl": -750,
        "net_pnl": -790,
        "expiry": "2026-06-04",
        "premium_decay_risk": "HIGH",
    }
    row.update(overrides)
    return row


def _open(**overrides):
    row = {
        "trade_id": "T2",
        "decision_id": "D2",
        "symbol": "NIFTY",
        "mode": "PAPER",
        "strategy": "bear_put_spread",
        "status": "PAPER_OPEN",
        "entry_time": "2026-06-04T11:00:00",
        "entry_spread_value": 30,
        "unrealized_pnl": 120,
    }
    row.update(overrides)
    return row


def test_trade_review_journal_contract_builds_from_published_rows_and_separates_pnl():
    contract = build_trade_review_journal(
        selected_symbol="NIFTY",
        mode="PAPER",
        start="2026-06-04",
        end="2026-06-04",
        closed_trades=[_closed()],
        open_trades=[_open()],
        loss_attribution=[{"trade_id": "T1", "symbol": "NIFTY", "loss_reason": "PREMIUM_DECAY"}],
    ).to_dict()
    assert contract["selected_symbol"] == "NIFTY"
    assert len(contract["booked_closed_rows"]) == 1
    assert len(contract["open_unrealized_rows"]) == 1
    assert contract["booked_closed_rows"][0]["pnl_state"] == "BOOKED_CLOSED"
    assert contract["open_unrealized_rows"][0]["pnl_state"] == "OPEN_UNREALIZED"
    assert contract["summary"]["net_booked_pnl"] == -790
    assert contract["summary"]["open_unrealized_pnl"] == 120
    assert contract["safety_contract"]["broker_kite_call"] is False
    assert contract["safety_contract"]["historical_fetch_from_dashboard"] is False


def test_loss_reason_classification_required_cases():
    assert classify_loss_reason({"message": "theta premium_decay high same_day_expiry"}) == "PREMIUM_DECAY"
    assert classify_loss_reason({"slippage_status": "SLIPPAGE_BREACH wide_spread"}) == "WIDE_SPREAD_SLIPPAGE"
    assert classify_loss_reason({"protection_status": "PROTECTION_MISSING"}) == "PROTECTION_MISSING"
    assert classify_loss_reason({"fill_verified": "NO FILL_UNVERIFIED"}) == "FILL_UNVERIFIED"


def test_improvement_action_required_cases():
    same_day = _closed(loss_reason="PREMIUM_DECAY")
    assert classify_improvement_action(same_day, "PREMIUM_DECAY") == "BLOCK_SAME_DAY_EXPIRY"
    assert classify_improvement_action({"message": "SPREAD_COLLAPSE missing_sl"}, "EXIT_DELAY") == "FORCE_SPREAD_VALUE_SL"


def test_trade_review_empty_state_has_no_fake_trades():
    contract = build_trade_review_journal(selected_symbol="NIFTY").to_dict()
    assert contract["empty_state"]["is_empty"] is True
    assert contract["empty_state"]["fake_rows"] is False
    assert contract["review_rows"] == []
    assert contract["summary"]["total_review_rows"] == 0


def test_trade_review_page_registered_and_renders_tables():
    page = get_page_definition("tradereviewjournal")
    assert page is not None
    assert page.data_contract_key == "trade_review_journal"
    assert page.supports_selected_symbol is True
    contract = build_trade_review_journal(selected_symbol="NIFTY", closed_trades=[_closed()]).to_dict()
    html = render_dashboard_page("tradereviewjournal", contract)
    assert "tradeReviewSummary" in html
    assert "tradeReviewBookedClosed" in html
    assert "tradeReviewOpenUnrealized" in html
    assert "tradeReviewLossReasons" in html
    assert "tradeReviewImprovementActions" in html
    assert "broker_kite_call" in html
    assert "historical_fetch_from_dashboard" in html


def test_data_service_endpoint_projection_and_page_api_are_safe(monkeypatch):
    service = RealtimeDashboardDataService(dashboard_config={"benchmark": {"enabled": False}})
    contract = build_trade_review_journal(selected_symbol="NIFTY", closed_trades=[_closed()]).to_dict()
    monkeypatch.setattr(service, "dashboard_payload", lambda start, end, mode, instrument: {"dashboard_pages": {"trade_review_journal": contract}})
    payload = service.trade_review_journal_payload("2026-06-04", "2026-06-04", "PAPER", "NIFTY")
    assert payload["status"] == "OK"
    assert payload["broker_kite_call"] is False
    assert payload["telegram_api_call"] is False
    assert payload["order_api_call"] is False
    assert payload["historical_fetch_from_dashboard"] is False
    assert payload["decision_recompute_from_dashboard"] is False
    page_payload = service.dashboard_page_payload("tradereviewjournal", "2026-06-04", "2026-06-04", "PAPER", "NIFTY", limit=3)
    assert page_payload["page_id"] == "tradereviewjournal"
    assert page_payload["data_contract_key"] == "trade_review_journal"
    assert page_payload["safety_contract"]["broker_kite_call"] is False


def test_page_api_registry_and_drilldowns_include_trade_review_journal():
    definition = get_dashboard_page_api_definition("tradereviewjournal")
    assert definition is not None
    assert definition.api_path == "/api/dashboard/page/tradereviewjournal"
    links = {page_id: title for title, page_id, _ in DRILLDOWN_LINKS}
    assert links["tradereviewjournal"] == "Trade Review Journal"
    from optionedge_ai.realtime_dashboard.backtest_replay_trust import build_backtest_replay_trust
    replay = build_backtest_replay_trust(selected_symbol="NIFTY", replay_rows=[{"symbol": "NIFTY", "trade_id": "T1"}]).to_dict()
    assert any(link["page_id"] == "tradereviewjournal" for link in replay["drilldown_links"])


def test_prior_phase_pages_still_render():
    for page_id in ["backtestreplaytrust", "strategyscenario", "optionchainpro", "positionrisk", "executiontruth", "commandcockpit", "configgovernance", "runtimecontrol", "decisiontruth"]:
        assert get_page_definition(page_id) is not None
        html = render_dashboard_page(page_id, {})
        assert "Safety Contract" in html or "page-" in html or "readonly" in html


def test_no_forbidden_broker_order_or_historical_fetch_imports_in_journal_modules():
    files = [
        Path("optionedge_ai/realtime_dashboard/trade_review_journal.py"),
        Path("optionedge_ai/realtime_dashboard/page_renderers/trade_review_journal_page.py"),
    ]
    forbidden = ["KiteConnect", "KiteTicker", "fetch_historical", "fetch_option_premiums", "place_order", "DecisionPipeline", "telegram.Bot", "requests.post"]
    for path in files:
        text = path.read_text(encoding="utf-8")
        for token in forbidden:
            assert token not in text
    launch = Path(".vscode/launch.json")
    assert launch.exists()
    assert "OptionEdge_AI - Continuous Paper" in launch.read_text(encoding="utf-8")
