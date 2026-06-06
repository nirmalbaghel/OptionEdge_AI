from __future__ import annotations

from datetime import datetime, timedelta

from optionedge_ai.contracts.enums import OptionType, TransactionType
from optionedge_ai.contracts.models import OptionChainSnapshot, OptionLeg
from optionedge_ai.quant import ProfessionalScenarioEngine
from optionedge_ai.risk_reward.rr_calculator import RiskRewardCalculator
from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML


class DummySettings:
    def __init__(self, data=None):
        self.data = data or {}
    def get(self, key, default=None):
        return self.data.get(key, default)


def _chain(spot=24000.0):
    expiry = (datetime.now() + timedelta(days=7)).date().isoformat()
    rows = []
    for k in range(23600, 24450, 100):
        rows.append({
            "tradingsymbol": f"NIFTYTEST{k}CE", "strike": float(k), "option_type": "CE",
            "ce_ltp": max(1.0, spot-k)*0.1+55, "ce_bid": 54, "ce_ask": 56, "bid": 54, "ask": 56,
            "bid_qty": 1000, "ask_qty": 1000,
        })
    return OptionChainSnapshot(datetime.now(), "NIFTY", expiry, spot, rows, atm_strike=spot)


def _bull_call_spread():
    expiry = (datetime.now() + timedelta(days=7)).date().isoformat()
    return [
        OptionLeg("NIFTY", expiry, 24000, OptionType.CE, TransactionType.BUY, 65, price=90, theta=-4.0, vega=5.0, lot_size=65),
        OptionLeg("NIFTY", expiry, 24100, OptionType.CE, TransactionType.SELL, 65, price=45, theta=-2.0, vega=3.0, lot_size=65),
    ]


def test_professional_scenario_engine_returns_required_metrics():
    settings = DummySettings({
        "quant_scenario.enabled": True,
        "quant_scenario.fail_closed": True,
        "quant_scenario.min_distribution_quality": 20,
        "quant_scenario.min_probability_of_profit": 0.01,
        "quant_scenario.min_expected_r": -10,
        "quant_scenario.max_probability_50pct_loss": 1,
        "quant_scenario.max_probability_max_loss": 1,
        "quant_scenario.max_tail_risk_score": 100,
    })
    report = ProfessionalScenarioEngine(settings).evaluate(
        instrument="NIFTY", strategy="bull_call_spread", spot=24000, legs=_bull_call_spread(), chain=_chain(), volatility_report={"atm_iv": 0.22, "dte_days": 7, "put_skew": 0.02, "call_skew": 0.01}, min_rr=0.1, min_pop=0.01
    )
    assert report.distribution_quality > 0
    assert 0 <= report.probability_of_profit <= 1
    assert 0 <= report.probability_of_max_loss <= 1
    assert report.p5_payoff <= report.p50_payoff <= report.p95_payoff
    assert "total_cost" in report.costs
    assert report.scenario_samples


def test_rr_calculator_exposes_scenario_audit_fields():
    rr = RiskRewardCalculator(settings=DummySettings({
        "quant_scenario.min_distribution_quality": 20,
        "quant_scenario.min_expected_r": -10,
        "quant_scenario.max_probability_50pct_loss": 1,
        "quant_scenario.max_probability_max_loss": 1,
        "quant_scenario.max_tail_risk_score": 100,
    })).evaluate(24000, _bull_call_spread(), 0.1, 0.01, instrument="NIFTY", strategy="bull_call_spread", chain=_chain(), volatility_report={"atm_iv": 0.22, "dte_days": 7})
    assert rr.scenario_report
    assert rr.rejection_stage == "PROFESSIONAL_POP_EV_SCENARIO"
    assert hasattr(rr, "probability_of_target_hit")
    assert hasattr(rr, "theta_decay_adjusted_ev")


def test_dashboard_has_grouped_pages_and_global_professional_table_framework():
    assert 'data-page="datatruthgate"' in DASHBOARD_HTML
    assert 'data-page="quantscenario"' in DASHBOARD_HTML
    assert 'Data Truth Gate' in DASHBOARD_HTML
    assert 'Professional POP / EV Scenario Engine' in DASHBOARD_HTML
    assert 'Global Professional Table Framework' in DASHBOARD_HTML
    assert 'white-space:nowrap!important' in DASHBOARD_HTML
    assert 'function tableCellHtml' in DASHBOARD_HTML
