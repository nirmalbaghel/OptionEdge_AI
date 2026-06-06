from pathlib import Path

from optionedge_ai.broker_truth import BrokerTruthReconciler
from optionedge_ai.small_capital import SmallCapitalStrategyGovernor
from optionedge_ai.chart_snapshot import ChartSnapshotGenerator
from optionedge_ai.notifications.notification_models import NotificationEnvelope
from optionedge_ai.notifications.notification_template_engine import NotificationTemplateEngine


def test_broker_truth_blocks_quantity_mismatch():
    gate = BrokerTruthReconciler({"quantity_tolerance": 0, "block_on_open_orders": True})
    report = gate.reconcile(
        internal_positions=[{"exchange":"NFO","product":"MIS","tradingsymbol":"BANKNIFTY26MAY54000CE","quantity":30,"average_price":100,"pnl":0}],
        broker_positions=[{"exchange":"NFO","product":"MIS","tradingsymbol":"BANKNIFTY26MAY54000CE","quantity":0,"average_price":0,"pnl":0}],
        broker_orders=[],
        broker_readable=True,
        mode="LIVE",
    )
    assert not report.approved
    assert any(d.diff_type == "QUANTITY_MISMATCH" for d in report.differences)


def test_small_capital_governor_allows_defined_risk_affordable_trade():
    gov = SmallCapitalStrategyGovernor({"min_capital_efficiency_score": 55})
    decision = gov.evaluate(
        candidate={"strategy":"bull_call_spread","required_capital":800,"max_loss":800,"expected_reward":1600,"risk_reward":2.0,"probability_of_profit":0.52,"liquidity_score":85,"lot_size":30},
        available_capital=50000,
        lot_size=30,
        mode="PAPER",
    )
    assert decision.approved
    assert decision.suggested_quantity in {30, 60}
    assert decision.opportunity_band in {"A_GRADE_TRADE", "B_GRADE_REDUCED_SIZE"}


def test_small_capital_governor_blocks_expensive_restricted_trade():
    gov = SmallCapitalStrategyGovernor({"min_capital_efficiency_score": 58})
    decision = gov.evaluate(
        candidate={"strategy":"synthetic_future_arbitrage","required_capital":12000,"max_loss":12000,"expected_reward":1000,"risk_reward":0.5,"probability_of_profit":0.4,"liquidity_score":50,"lot_size":30},
        available_capital=30000,
        lot_size=30,
        mode="LIVE",
    )
    assert not decision.approved
    assert "restricted" in decision.reason.lower() or "exceeds" in decision.reason.lower()


def test_chart_snapshot_generator_creates_real_file(tmp_path):
    candles = []
    price = 100.0
    for i in range(20):
        candles.append({"time": f"09:{15+i:02d}", "open": price, "high": price+2, "low": price-1, "close": price+1, "volume": 1000+i})
        price += 0.5
    gen = ChartSnapshotGenerator(output_dir=str(tmp_path))
    res = gen.generate(symbol="NIFTY", candles=candles, event_type="TRADE_SETUP_FORMING", entry=105, stop_loss=102, target=112)
    assert res.status == "OK"
    assert Path(res.image_path).exists()


def test_telegram_template_does_not_show_local_image_path():
    env = NotificationEnvelope(alert_id="1", timestamp="now", severity="INFO", category="TRADE_SETUP_FORMING", message="Setup forming", metadata={"chart_image_path":"C:/secret/path.png", "symbol":"NIFTY"})
    text = NotificationTemplateEngine().render_text(env)
    assert "secret/path" not in text
    assert "chart_image_path" not in text
    assert "NIFTY" in text
