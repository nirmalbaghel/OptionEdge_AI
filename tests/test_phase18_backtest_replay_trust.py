from __future__ import annotations

from pathlib import Path

from optionedge_ai.realtime_dashboard.backtest_replay_trust import (
    build_backtest_replay_trust,
    build_trust_warnings,
    classify_replay_truth,
)
from optionedge_ai.realtime_dashboard.data_service import RealtimeDashboardDataService
from optionedge_ai.realtime_dashboard.page_api import build_page_payload_envelope, get_dashboard_page_api_definition
from optionedge_ai.realtime_dashboard.page_registry import get_page_definition, render_dashboard_page
from optionedge_ai.realtime_dashboard.strategy_scenario import build_strategy_scenario
from optionedge_ai.realtime_dashboard.unified_cockpit import DRILLDOWN_LINKS


def _premium(**overrides):
    row = {
        "symbol": "NIFTY",
        "timestamp": "2026-06-04T09:25:00",
        "tradingsymbol": "NIFTY26JUN25000CE",
        "strike": 25000,
        "option_type": "CE",
        "ltp": 100,
        "bid": 99,
        "ask": 100,
        "iv": 12.5,
        "oi": 10000,
    }
    row.update(overrides)
    return row


def _replay(**overrides):
    row = {
        "symbol": "NIFTY",
        "replay_date": "2026-06-04",
        "mode": "PAPER",
        "replay_truth_mode": "REAL_OPTION_PREMIUM",
        "data_quality_score": 92,
        "option_data_coverage_pct": 100,
        "candle_coverage_pct": 100,
        "replay_manifest_status": "COMPLETE",
        "source_dataset": "ChronoMarket Vault",
        "selected_strategy": "bull_call_spread",
        "trade_id": "T1",
        "decision_id": "D1",
        "entry_time": "2026-06-04T09:25:00",
        "exit_time": "2026-06-04T10:15:00",
        "entry_spread_value": 40,
        "exit_spread_value": 70,
        "gross_pnl": 1500,
        "net_pnl": 1450,
        "pnl_state": "BOOKED_CLOSED",
    }
    row.update(overrides)
    return row


def _leg():
    return {"side": "BUY", "option_type": "CE", "strike": 25000, "entry_price": 100, "exit_price": 130, "quantity": 50}


def test_backtest_replay_trust_contract_builds_from_published_rows():
    contract = build_backtest_replay_trust(
        selected_symbol="NIFTY",
        replay_rows=[_replay(strategy_leg_rows=[_leg()])],
        option_premium_rows=[_premium()],
        cmv_manifest_rows=[{"symbol": "NIFTY", "status": "COMPLETE", "quality_score": 92}],
        decision_truth_rows=[{"symbol": "NIFTY", "decision_id": "D1", "status": "APPROVED"}],
    ).to_dict()
    assert contract["selected_symbol"] == "NIFTY"
    assert contract["replay_truth_mode"] == "REAL_OPTION_PREMIUM"
    assert contract["trade_id"] == "T1"
    assert contract["source_contract"]["broker_kite_call"] is False
    assert contract["source_contract"]["historical_fetch_from_dashboard"] is False
    assert contract["safety_contract"]["fake_dummy_values"] is False


def test_replay_truth_classification_modes():
    assert classify_replay_truth(replay_rows=[_replay()], option_premium_rows=[_premium()], manifest_rows=[{"status": "COMPLETE"}], option_data_coverage_pct=100) == "REAL_OPTION_PREMIUM"
    assert classify_replay_truth(replay_rows=[_replay(replay_truth_mode="")], option_premium_rows=[_premium()], manifest_rows=[], option_data_coverage_pct=55) == "PARTIAL_OPTION_PREMIUM"
    assert classify_replay_truth(replay_rows=[_replay(replay_truth_mode="INDEX_PROXY")], option_premium_rows=[], manifest_rows=[]) == "INDEX_PROXY"
    assert classify_replay_truth(replay_rows=[], option_premium_rows=[], manifest_rows=[]) == "DATA_MISSING"


def test_trust_warnings_for_missing_proxy_and_incomplete_pnl():
    warnings = build_trust_warnings(
        replay_truth_mode="INDEX_PROXY",
        data_quality_score=50,
        option_data_coverage_pct=0,
        replay_manifest_status="MISSING",
        option_premium_rows=[],
        strategy_leg_rows=[],
        exit_spread_value="",
        net_pnl="",
    )
    codes = {w["warning_code"] for w in warnings}
    assert {"INDEX_PROXY_USED", "OPTION_PREMIUM_MISSING", "LOW_DATA_QUALITY", "MISSING_REPLAY_MANIFEST", "MISSING_LEG_REPLAY", "MISSING_EXIT_PRICE", "PNL_NOT_TRUSTED"}.issubset(codes)


def test_missing_data_does_not_generate_fake_trades_prices_or_pnl():
    contract = build_backtest_replay_trust(selected_symbol="NIFTY").to_dict()
    assert contract["replay_truth_mode"] == "DATA_MISSING"
    assert contract["empty_state"]["fake_rows"] is False
    assert contract["trade_id"] == ""
    assert contract["entry_spread_value"] == ""
    assert contract["net_pnl"] == ""
    assert contract["option_premium_rows"] == []


def test_backtest_replay_trust_page_registered_and_renders_sections():
    page = get_page_definition("backtestreplaytrust")
    assert page is not None
    assert page.data_contract_key == "backtest_replay_trust"
    assert page.supports_selected_symbol is True
    contract = build_backtest_replay_trust(selected_symbol="NIFTY", replay_rows=[_replay(strategy_leg_rows=[_leg()])], option_premium_rows=[_premium()], cmv_manifest_rows=[{"status": "COMPLETE"}]).to_dict()
    html = render_dashboard_page("backtestreplaytrust", contract)
    assert "backtestReplayTruthBanner" in html
    assert "backtestReplayTimeline" in html
    assert "backtestReplayDecisionJourney" in html
    assert "backtestReplayOptionPremiums" in html
    assert "backtestReplayWarnings" in html
    assert "historical_fetch_from_dashboard" in html


def test_data_service_endpoint_projection_and_page_api_are_safe(monkeypatch):
    service = RealtimeDashboardDataService(dashboard_config={"benchmark": {"enabled": False}})
    contract = build_backtest_replay_trust(selected_symbol="NIFTY", replay_rows=[_replay(strategy_leg_rows=[_leg()])], option_premium_rows=[_premium()], cmv_manifest_rows=[{"status": "COMPLETE"}]).to_dict()
    monkeypatch.setattr(service, "dashboard_payload", lambda start, end, mode, instrument: {"dashboard_pages": {"backtest_replay_trust": contract}})
    payload = service.backtest_replay_trust_payload("2026-06-04", "2026-06-04", "PAPER", "NIFTY")
    assert payload["status"] == "OK"
    assert payload["broker_kite_call"] is False
    assert payload["telegram_api_call"] is False
    assert payload["order_api_call"] is False
    assert payload["historical_fetch_from_dashboard"] is False
    assert payload["decision_recompute_from_dashboard"] is False
    page_payload = service.dashboard_page_payload("backtestreplaytrust", "2026-06-04", "2026-06-04", "PAPER", "NIFTY", limit=3)
    assert page_payload["page_id"] == "backtestreplaytrust"
    assert page_payload["data_contract_key"] == "backtest_replay_trust"
    assert page_payload["safety_contract"]["broker_kite_call"] is False


def test_page_api_registry_and_drilldowns_include_backtest_replay_trust():
    definition = get_dashboard_page_api_definition("backtestreplaytrust")
    assert definition is not None
    assert definition.api_path == "/api/dashboard/page/backtestreplaytrust"
    envelope = build_page_payload_envelope(page_id="backtestreplaytrust", payload={"replay_timeline_rows": [{"id": i} for i in range(20)]}, selected_symbol="NIFTY", mode="PAPER", start="2026-06-04", end="2026-06-04", requested_limit=999999)
    assert envelope["status"] == "OK"
    assert envelope["row_limit"]["clamped"] is True
    links = {page_id: title for title, page_id, _ in DRILLDOWN_LINKS}
    assert links["backtestreplaytrust"] == "Backtest Replay Trust"
    scenario = build_strategy_scenario(selected_symbol="NIFTY", strategy_rows=[{"symbol": "NIFTY", "strategy": "bull_call_spread", "legs": [_leg()]}]).to_dict()
    assert any(link["page_id"] == "backtestreplaytrust" for link in scenario["drilldown_links"])


def test_existing_backtest_payload_methods_still_exist_without_new_page_fetch(monkeypatch):
    service = RealtimeDashboardDataService(dashboard_config={"benchmark": {"enabled": False}})
    monkeypatch.setattr(service, "datewise_backtest_payload", lambda instrument="NIFTY", date_value=None: {"status": "OK", "instrument": instrument, "date": date_value})
    monkeypatch.setattr(service, "backtest_replay_pro_payload", lambda instrument="NIFTY", date_value=None: {"status": "OK", "steps": []})
    assert service.datewise_backtest_payload("NIFTY", "2026-06-04")["status"] == "OK"
    assert service.backtest_replay_pro_payload("NIFTY", "2026-06-04")["status"] == "OK"


def test_phase17_to_phase4_pages_still_render():
    for page_id in ["strategyscenario", "optionchainpro", "positionrisk", "executiontruth", "commandcockpit", "configgovernance", "runtimecontrol", "decisiontruth"]:
        assert get_page_definition(page_id) is not None
        html = render_dashboard_page(page_id, {})
        assert "Safety Contract" in html or "page-" in html or "readonly" in html


def test_no_forbidden_runtime_or_historical_fetch_imports_in_replay_trust_modules():
    files = [
        Path("optionedge_ai/realtime_dashboard/backtest_replay_trust.py"),
        Path("optionedge_ai/realtime_dashboard/page_renderers/backtest_replay_trust_page.py"),
    ]
    forbidden = ["KiteConnect", "KiteTicker", "fetch_historical", "fetch_option_premiums", "place_order", "DecisionPipeline", "telegram.Bot", "requests.post"]
    for path in files:
        text = path.read_text()
        for token in forbidden:
            assert token not in text
    launch = Path(".vscode/launch.json")
    assert launch.exists()
    assert "OptionEdge_AI - Continuous Paper" in launch.read_text(encoding="utf-8")
