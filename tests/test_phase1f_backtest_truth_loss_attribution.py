from pathlib import Path

from optionedge_ai.backtesting.datewise_replay_service import DatewiseReplayBacktestService
from optionedge_ai.backtesting.loss_reason_attribution_engine import LossReasonAttributionEngine
from optionedge_ai.backtesting.production_equivalent_backtest_engine import ProductionEquivalentBacktestEngine
from optionedge_ai.decision_truth.models import StrategyDecisionTruth


def _write_candles(path: Path, symbol: str = "NIFTY"):
    path.parent.mkdir(parents=True, exist_ok=True)
    base = 24000 if symbol == "NIFTY" else 55000
    lines = ["date,open,high,low,close,volume"]
    for i in range(90):
        hh = 9 + (15 + i) // 60
        mm = (15 + i) % 60
        o = base - i * 4
        c = o - 3 + (12 if i % 10 == 5 else 0)
        h = max(o, c) + 10
        l = min(o, c) - 8
        lines.append(f"2026-05-29T{hh:02d}:{mm:02d}:00+05:30,{o},{h},{l},{c},100")
    path.write_text("\n".join(lines), encoding="utf-8")


def _real_option_replay():
    return {
        "status": "OK",
        "trades": [
            {
                "trade_id": "T1",
                "net_pnl": -100.0,
                "data_quality": "OK",
                "legs": [
                    {"tradingsymbol": "NIFTY_CE_24000", "entry_price": 100.0, "exit_price": 95.0},
                    {"tradingsymbol": "NIFTY_CE_24100", "entry_price": 80.0, "exit_price": 75.0},
                ],
            }
        ],
    }


def test_proxy_mode_shows_strong_warning_and_never_claims_exact_option_pnl(tmp_path):
    hist = tmp_path / "historical"
    _write_candles(hist / "NIFTY_2026-05-29_1m_kite.csv")
    svc = DatewiseReplayBacktestService(str(hist), str(tmp_path / "reports"))
    payload = svc.run("NIFTY", "2026-05-29")
    assert payload["mode"] == "INDEX_PROXY_BACKTEST"
    assert payload["exact_option_premium_used"] is False
    assert payload["production_path_used"] is False
    assert "not exact option premium P&L" in payload["warning"]
    assert payload["backtest_mode_proof"]["backtest_mode"] == "INDEX_PROXY_BACKTEST"
    assert payload["backtest_mode_proof"]["exact_option_premium_used"] is False


def test_partial_data_mode_shows_missing_truth_layers(tmp_path):
    engine = ProductionEquivalentBacktestEngine(tmp_path / "historical")
    truth = engine.evaluate(instrument="NIFTY", date="2026-05-29", option_replay=_real_option_replay()).to_dict()
    assert truth["backtest_mode"] == "PARTIAL_OPTION_DATA_BACKTEST"
    assert truth["exact_option_premium_used"] is True
    assert truth["option_chain_snapshot_used"] is False
    assert "historical_option_chain_snapshots" in truth["missing_truth_layers"]
    assert "Partial option-data" in truth["warning"]


def test_real_option_mode_requires_premium_and_chain_snapshots(tmp_path):
    hist = tmp_path / "historical"
    chain = hist / "option_chain" / "NIFTY_2026-05-29_option_chain_snapshots.csv"
    chain.parent.mkdir(parents=True, exist_ok=True)
    chain.write_text("timestamp,strike,ce_bid,ce_ask,pe_bid,pe_ask\n", encoding="utf-8")
    engine = ProductionEquivalentBacktestEngine(hist)
    truth = engine.evaluate(instrument="NIFTY", date="2026-05-29", option_replay=_real_option_replay()).to_dict()
    assert truth["backtest_mode"] == "REAL_OPTION_PREMIUM_BACKTEST"
    assert truth["production_path_used"] is True
    assert truth["exact_option_premium_used"] is True
    assert truth["option_chain_snapshot_used"] is True
    assert truth["executable_bid_ask_used"] is True
    assert truth["expiry_optimizer_used"] is True
    assert truth["strike_optimizer_used"] is True
    assert truth["late_entry_detector_used"] is True
    assert truth["spread_value_exit_truth_used"] is True


def test_loss_attribution_identifies_late_entry():
    out = LossReasonAttributionEngine().attribute(
        trade={"net_pnl": -100},
        context={"late_entry_status": "LATE_CHASE"},
        backtest_mode="REAL_OPTION_PREMIUM_BACKTEST",
    ).to_dict()
    assert out["primary_loss_reason"] == "LATE_ENTRY"


def test_loss_attribution_identifies_wrong_expiry():
    out = LossReasonAttributionEngine().attribute(trade={"net_pnl": -100}, context={"expiry_quality": "THETA_DOMINATED"}, backtest_mode="REAL_OPTION_PREMIUM_BACKTEST").to_dict()
    assert out["primary_loss_reason"] == "WRONG_EXPIRY"


def test_loss_attribution_identifies_wrong_strike_and_bad_width():
    wrong_strike = LossReasonAttributionEngine().attribute(trade={"net_pnl": -100}, context={"strike_quality": "POOR"}, backtest_mode="REAL_OPTION_PREMIUM_BACKTEST").to_dict()
    bad_width = LossReasonAttributionEngine().attribute(trade={"net_pnl": -100}, context={"spread_width_quality": "BAD"}, backtest_mode="REAL_OPTION_PREMIUM_BACKTEST").to_dict()
    assert wrong_strike["primary_loss_reason"] == "WRONG_STRIKE"
    assert bad_width["primary_loss_reason"] == "BAD_SPREAD_WIDTH"


def test_loss_attribution_identifies_premium_theta_liquidity_and_exit_delay():
    engine = LossReasonAttributionEngine()
    assert engine.attribute(trade={"net_pnl": -100}, context={"premium_risk_status": "HIGH"}, backtest_mode="REAL_OPTION_PREMIUM_BACKTEST").primary_loss_reason == "PREMIUM_TOO_EXPENSIVE"
    assert engine.attribute(trade={"net_pnl": -100}, context={"theta_risk_status": "SAME_DAY_THETA_DOMINANCE"}, backtest_mode="REAL_OPTION_PREMIUM_BACKTEST").primary_loss_reason == "THETA_DECAY"
    assert engine.attribute(trade={"net_pnl": -100}, context={"liquidity_status": "WIDE_BID_ASK"}, backtest_mode="REAL_OPTION_PREMIUM_BACKTEST").primary_loss_reason == "LIQUIDITY_EXECUTION_COST"
    assert engine.attribute(trade={"net_pnl": -100}, context={"exit_truth_state": "EXIT_CRITICAL_COLLAPSE"}, backtest_mode="REAL_OPTION_PREMIUM_BACKTEST").primary_loss_reason == "SPREAD_COLLAPSE_EXIT_DELAY"


def test_loss_attribution_identifies_proxy_artifact_and_broker_truth_issues():
    engine = LossReasonAttributionEngine()
    proxy = engine.attribute(trade={"net_pnl_proxy": -100, "pnl_mode": "INDEX_PROXY"}, context={}, backtest_mode="INDEX_PROXY_BACKTEST").to_dict()
    fill = engine.attribute(trade={"net_pnl": -100}, context={"fill_verification_status": "NO"}, backtest_mode="REAL_OPTION_PREMIUM_BACKTEST").to_dict()
    mismatch = engine.attribute(trade={"net_pnl": -100}, context={"position_match_status": "MISMATCH"}, backtest_mode="REAL_OPTION_PREMIUM_BACKTEST").to_dict()
    broker = engine.attribute(trade={"net_pnl": -100}, context={"broker_fill_status": "MISMATCH"}, backtest_mode="REAL_OPTION_PREMIUM_BACKTEST").to_dict()
    assert proxy["primary_loss_reason"] == "DATA_PROXY_ARTIFACT"
    assert fill["primary_loss_reason"] == "FILL_UNVERIFIED"
    assert mismatch["primary_loss_reason"] == "POSITION_MISMATCH"
    assert broker["primary_loss_reason"] == "BROKER_FILL_MISMATCH"


def test_strategy_decision_truth_includes_backtest_and_loss_fields():
    truth = StrategyDecisionTruth(
        backtest_truth_mode="REAL_OPTION_PREMIUM_BACKTEST",
        production_path_used=True,
        exact_option_premium_used=True,
        option_chain_snapshot_used=True,
        executable_bid_ask_used=True,
        missing_data_impact="NONE",
        primary_loss_reason="THETA_DECAY",
        secondary_loss_reasons=["PREMIUM_TOO_EXPENSIVE"],
        loss_attribution_confidence=0.8,
        loss_attribution_evidence=["theta risk high"],
        next_fix_area="ExpirySelectionEngine + Premium Risk",
    ).to_dict()
    assert truth["backtest_truth_mode"] == "REAL_OPTION_PREMIUM_BACKTEST"
    assert truth["production_path_used"] is True
    assert truth["primary_loss_reason"] == "THETA_DECAY"
    assert truth["secondary_loss_reasons"] == ["PREMIUM_TOO_EXPENSIVE"]
