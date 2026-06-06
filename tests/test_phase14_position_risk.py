from pathlib import Path

from optionedge_ai.realtime_dashboard.position_risk import (
    PositionRiskClassification,
    build_payoff_profile,
    build_position_risk,
    classify_position_risk,
)
from optionedge_ai.realtime_dashboard.page_registry import get_page_definition, render_dashboard_page
from optionedge_ai.realtime_dashboard.page_renderers.position_risk_page import render_position_risk_page
from optionedge_ai.realtime_dashboard.data_service import RealtimeDashboardDataService
from optionedge_ai.realtime_dashboard.unified_cockpit import DRILLDOWN_LINKS


def test_position_risk_contract_builds_from_published_rows_and_separates_pnl():
    contract = build_position_risk(
        selected_symbol="NIFTY",
        open_positions=[{
            "trade_id": "T1", "symbol": "NIFTY", "status": "OPEN", "strategy": "bull_call_spread",
            "entry_spread_value": 10, "current_spread_value": 16, "unrealized_pnl": 300,
            "protection_status": "VERIFIED", "fill_verified": "YES", "sl_verified": "YES", "target_verified": "YES",
            "legs": [
                {"tradingsymbol": "NIFTY24JUN22000CE", "option_type": "CE", "side": "BUY", "strike": 22000, "entry_price": 100, "quantity": 50},
                {"tradingsymbol": "NIFTY24JUN22100CE", "option_type": "CE", "side": "SELL", "strike": 22100, "entry_price": 60, "quantity": 50},
            ],
        }],
        closed_trades=[{"trade_id": "T0", "symbol": "NIFTY", "status": "CLOSED", "net_pnl": 1200}],
    ).to_dict()
    assert contract["summary"]["open_positions"] == 1
    assert contract["summary"]["closed_positions"] == 1
    assert contract["summary"]["unrealized_pnl"] == 300
    assert contract["summary"]["booked_pnl"] == 1200
    assert contract["position_rows"][0]["pnl_state"] == "OPEN_UNREALIZED"
    assert contract["payoff_profiles"][0]["available"] is True
    assert contract["scenario_rows"]


def test_position_risk_classification_rules():
    assert classify_position_risk({})[0] == PositionRiskClassification.DATA_MISSING.value
    assert classify_position_risk({"status": "CLOSED"})[0] == PositionRiskClassification.POSITION_CLOSED.value
    assert classify_position_risk({"status": "OPEN", "protection_status": "MISSING", "fill_verified": "YES"})[0] == PositionRiskClassification.UNPROTECTED_UNSAFE.value
    assert classify_position_risk({"status": "OPEN", "fill_verified": "NO"})[0] == PositionRiskClassification.FILL_UNVERIFIED_UNSAFE.value
    assert classify_position_risk({"status": "OPEN", "fill_verified": "YES", "protection_status": "VERIFIED", "exit_truth_state": "EXIT_CRITICAL_COLLAPSE"})[0] == PositionRiskClassification.SPREAD_COLLAPSE_EXIT_REQUIRED.value
    assert classify_position_risk({"status": "OPEN", "fill_verified": "YES", "protection_status": "VERIFIED", "theta_burn_risk": "HIGH"})[0] == PositionRiskClassification.THETA_BURN_RISK.value
    assert classify_position_risk({"status": "OPEN", "fill_verified": "YES", "protection_status": "VERIFIED", "iv_crush_risk": "HIGH"})[0] == PositionRiskClassification.IV_CRUSH_RISK.value


def test_payoff_profile_missing_legs_and_debit_spread_math():
    missing = build_payoff_profile({}).to_dict()
    assert missing["available"] is False
    assert missing["unavailable_reason"] == "MISSING_LEG_DATA"
    profile = build_payoff_profile({"underlying_price": 22050}, [
        {"option_type": "CE", "side": "BUY", "strike": 22000, "entry_price": 100, "quantity": 1},
        {"option_type": "CE", "side": "SELL", "strike": 22100, "entry_price": 60, "quantity": 1},
    ]).to_dict()
    assert profile["available"] is True
    assert profile["breakeven"] == 22040
    assert profile["max_loss"] <= 0
    assert profile["max_profit"] >= 0
    assert len(profile["scenario_rows"]) == 5


def test_position_risk_page_registered_and_renders():
    page = get_page_definition("positionrisk")
    assert page is not None
    assert page.supports_selected_symbol is True
    assert page.data_contract_key == "position_risk"
    html = render_dashboard_page("positionrisk", {"selected_symbol": "NIFTY", "position_rows": [], "empty_state": {"is_empty": True, "fake_zeros": False}})
    assert "Position Risk Monitor" in html
    assert "positionRiskSummary" in html
    assert "Safety Contract" in html
    assert "No broker/Kite/Telegram/order API" in html
    assert "fake zeros" in html.lower()


def test_position_risk_renderer_tables():
    html = render_position_risk_page({
        "selected_symbol": "NIFTY",
        "risk_status": "PROTECTED_SAFE",
        "summary": {"open_positions": 1, "closed_positions": 0, "unrealized_pnl": 100, "booked_pnl": 0},
        "position_rows": [{"trade_id": "T1", "symbol": "NIFTY", "risk_classification": "PROTECTED_SAFE"}],
        "leg_summary": [{"trade_id": "T1", "leg_no": 1, "strike": 22000}],
        "payoff_profiles": [{"trade_id": "T1", "available": True, "max_profit": 60, "max_loss": -40, "breakeven": 22040}],
        "scenario_rows": [{"trade_id": "T1", "price_move_pct": 1, "estimated_pnl": 50}],
    })
    for section in ["positionRiskLegTable", "positionRiskPayoffTable", "positionRiskScenarioTable", "positionRiskProtectionTable", "positionRiskExitTable"]:
        assert section in html


def test_cockpit_drilldown_includes_position_risk_link():
    assert any(page_id == "positionrisk" for _, page_id, _ in DRILLDOWN_LINKS)


def test_data_service_position_risk_payload_does_not_call_external_apis(tmp_path):
    db = tmp_path / "empty.db"
    service = RealtimeDashboardDataService(db_url=f"sqlite:///{db}", csv_base_path=str(tmp_path), dashboard_config={})
    payload = service.position_risk_payload(None, None, "PAPER", "NIFTY")
    assert payload["broker_kite_call"] is False
    assert payload["telegram_api_call"] is False
    assert payload["order_api_call"] is False
    assert payload["decision_recompute_from_dashboard"] is False
    assert payload["payload"]["empty_state"]["fake_zeros"] is False


def test_old_execution_pages_and_launch_json_preserved():
    assert get_page_definition("executiontruth") is not None
    assert get_page_definition("commandcockpit") is not None
    assert get_page_definition("configgovernance") is not None
    assert get_page_definition("runtimecontrol") is not None
    launch = Path(".vscode/launch.json")
    assert launch.exists()
