from __future__ import annotations

from pathlib import Path

from optionedge_ai.realtime_dashboard.data_service import RealtimeDashboardDataService
from optionedge_ai.realtime_dashboard.page_api import build_page_payload_envelope, get_dashboard_page_api_definition
from optionedge_ai.realtime_dashboard.page_registry import get_page_definition, render_dashboard_page
from optionedge_ai.realtime_dashboard.position_risk import build_position_risk
from optionedge_ai.realtime_dashboard.strategy_scenario import build_strategy_scenario, build_payoff_model
from optionedge_ai.realtime_dashboard.unified_cockpit import DRILLDOWN_LINKS


def _call_spread_row(**overrides):
    row = {
        "symbol": "NIFTY",
        "trade_id": "T1",
        "decision_id": "D1",
        "strategy": "bull_call_spread",
        "mode": "PAPER",
        "expiry": "2026-06-04",
        "underlying_ltp": 25050,
        "quantity": 50,
        "entry_spread_value": 40,
        "current_spread_value": 65,
        "rr_ratio": 1.5,
        "probability_of_profit": 0.52,
        "expected_value": 125.0,
        "theta": -1.2,
        "vega": 2.0,
        "legs": [
            {"side": "BUY", "option_type": "CE", "strike": 25000, "entry_price": 100, "quantity": 50, "expiry": "2026-06-04"},
            {"side": "SELL", "option_type": "CE", "strike": 25100, "entry_price": 60, "quantity": 50, "expiry": "2026-06-04"},
        ],
    }
    row.update(overrides)
    return row


def _put_spread_row(**overrides):
    row = _call_spread_row(strategy="bear_put_spread", underlying_ltp=24950)
    row["legs"] = [
        {"side": "BUY", "option_type": "PE", "strike": 25000, "entry_price": 90, "quantity": 50},
        {"side": "SELL", "option_type": "PE", "strike": 24900, "entry_price": 50, "quantity": 50},
    ]
    row.update(overrides)
    return row


def test_strategy_scenario_contract_builds_from_published_rows():
    position_risk = build_position_risk(selected_symbol="NIFTY", open_positions=[_call_spread_row()]).to_dict()
    contract = build_strategy_scenario(selected_symbol="NIFTY", mode="PAPER", position_risk=position_risk).to_dict()
    assert contract["selected_symbol"] == "NIFTY"
    assert contract["strategy"] == "bull_call_spread"
    assert contract["trade_id"] == "T1"
    assert contract["safety_contract"]["broker_kite_call"] is False
    assert contract["safety_contract"]["order_api_call"] is False
    assert contract["summary"]["available"] is True


def test_bull_call_spread_payoff_points_calculate_from_published_legs():
    contract = build_strategy_scenario(selected_symbol="NIFTY", position_risk=build_position_risk(selected_symbol="NIFTY", open_positions=[_call_spread_row()]).to_dict()).to_dict()
    assert contract["max_profit"] != ""
    assert contract["max_loss"] != ""
    assert contract["breakeven_points"] == [25040.0]
    assert contract["payoff_points"]
    assert contract["calculation_source"].startswith("PUBLISHED_LEG_DATA_ONLY")


def test_bear_put_spread_payoff_points_calculate_from_published_legs():
    contract = build_strategy_scenario(selected_symbol="NIFTY", position_risk=build_position_risk(selected_symbol="NIFTY", open_positions=[_put_spread_row()]).to_dict()).to_dict()
    assert contract["strategy"] == "bear_put_spread"
    assert contract["breakeven_points"] == [24960.0]
    assert contract["payoff_points"]


def test_credit_spread_max_loss_max_profit_calculated_when_legs_exist():
    row = _call_spread_row(strategy="bear_call_credit_spread")
    row["legs"] = [
        {"side": "SELL", "option_type": "CE", "strike": 25100, "entry_price": 70, "quantity": 50},
        {"side": "BUY", "option_type": "CE", "strike": 25200, "entry_price": 30, "quantity": 50},
    ]
    payoff = build_payoff_model("bear_call_credit_spread", row["legs"], underlying_ltp=25050, quantity=50)
    assert payoff["available"] is True
    assert payoff["max_profit"] > 0
    assert payoff["max_loss"] < 0
    assert payoff["breakeven_points"] == [25140.0]


def test_missing_legs_and_unsupported_strategy_are_honest_unavailable_states():
    missing = build_strategy_scenario(selected_symbol="NIFTY", strategy_rows=[{"symbol": "NIFTY", "strategy": "bull_call_spread", "trade_id": "T2"}]).to_dict()
    assert missing["empty_state"]["is_empty"] is True
    assert missing["unavailable_reason"] == "MISSING_LEG_DATA"
    unsupported = build_strategy_scenario(selected_symbol="NIFTY", strategy_rows=[_call_spread_row(strategy="iron_condor")]).to_dict()
    assert unsupported["unavailable_reason"] == "UNSUPPORTED_STRATEGY_STRUCTURE"
    assert unsupported["payoff_points"] == []
    assert unsupported["scenario_matrix"] == []


def test_scenario_matrix_and_greek_iv_theta_rows_use_published_values_only():
    contract = build_strategy_scenario(selected_symbol="NIFTY", position_risk=build_position_risk(selected_symbol="NIFTY", open_positions=[_call_spread_row()]).to_dict()).to_dict()
    assert len(contract["scenario_matrix"]) == 63
    assert contract["greek_impact_rows"]
    assert contract["iv_shift_rows"]
    assert contract["theta_decay_rows"]
    assert all(row["data_truth_status"] == "PUBLISHED_LEG_DATA" for row in contract["scenario_matrix"])


def test_strategy_scenario_page_registered_and_renders_required_sections():
    page = get_page_definition("strategyscenario")
    assert page is not None
    assert page.data_contract_key == "strategy_scenario"
    assert page.supports_selected_symbol is True
    html = render_dashboard_page("strategyscenario", build_strategy_scenario(selected_symbol="NIFTY", position_risk=build_position_risk(selected_symbol="NIFTY", open_positions=[_call_spread_row()]).to_dict()).to_dict())
    assert "strategyScenarioRiskBanner" in html
    assert "strategyScenarioLegTable" in html
    assert "strategyScenarioPayoffTable" in html
    assert "strategyScenarioMatrix" in html
    assert "broker_kite_call" in html


def test_data_service_endpoint_projection_and_page_api_are_safe(monkeypatch):
    service = RealtimeDashboardDataService(dashboard_config={"benchmark": {"enabled": False}})
    contract = build_strategy_scenario(selected_symbol="NIFTY", position_risk=build_position_risk(selected_symbol="NIFTY", open_positions=[_call_spread_row()]).to_dict()).to_dict()
    monkeypatch.setattr(service, "dashboard_payload", lambda start, end, mode, instrument: {"dashboard_pages": {"strategy_scenario": contract}})
    payload = service.strategy_scenario_payload("2026-06-04", "2026-06-04", "PAPER", "NIFTY")
    assert payload["status"] == "OK"
    assert payload["broker_kite_call"] is False
    assert payload["telegram_api_call"] is False
    assert payload["order_api_call"] is False
    assert payload["decision_recompute_from_dashboard"] is False
    page_payload = service.dashboard_page_payload("strategyscenario", "2026-06-04", "2026-06-04", "PAPER", "NIFTY", limit=5)
    assert page_payload["page_id"] == "strategyscenario"
    assert page_payload["data_contract_key"] == "strategy_scenario"
    assert page_payload["safety_contract"]["broker_kite_call"] is False


def test_page_api_registry_and_drilldown_integrations_include_strategy_scenario():
    definition = get_dashboard_page_api_definition("strategyscenario")
    assert definition is not None
    assert definition.api_path == "/api/dashboard/page/strategyscenario"
    envelope = build_page_payload_envelope(page_id="strategyscenario", payload={"scenario_matrix": [{"id": i} for i in range(20)]}, selected_symbol="NIFTY", mode="PAPER", start="2026-06-04", end="2026-06-04", requested_limit=999999)
    assert envelope["status"] == "OK"
    assert envelope["row_limit"]["clamped"] is True
    links = {page_id: title for title, page_id, _ in DRILLDOWN_LINKS}
    assert links["strategyscenario"] == "Strategy Payoff + Scenario Matrix"
    pos = build_position_risk(selected_symbol="NIFTY", open_positions=[_call_spread_row()]).to_dict()
    assert any(link["page_id"] == "strategyscenario" for link in pos["drilldown_links"])


def test_phase16_option_chain_phase14_position_phase13_execution_pages_still_render():
    for page_id in ["optionchainpro", "positionrisk", "executiontruth", "commandcockpit", "configgovernance", "runtimecontrol", "decisiontruth"]:
        assert get_page_definition(page_id) is not None
        html = render_dashboard_page(page_id, {})
        assert "Safety Contract" in html or "page-" in html or "readonly" in html


def test_no_forbidden_runtime_imports_in_strategy_scenario_modules():
    files = [
        Path("optionedge_ai/realtime_dashboard/strategy_scenario.py"),
        Path("optionedge_ai/realtime_dashboard/page_renderers/strategy_scenario_page.py"),
    ]
    forbidden = ["KiteConnect", "KiteTicker", "place_order", "DecisionPipeline", "telegram.Bot", "requests.post"]
    for path in files:
        text = path.read_text()
        for token in forbidden:
            assert token not in text
    launch = Path(".vscode/launch.json")
    assert launch.exists()
    assert "OptionEdge_AI - Continuous Paper" in launch.read_text(encoding="utf-8")
