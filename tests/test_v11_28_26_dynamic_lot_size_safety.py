from pathlib import Path

import pytest

from optionedge_ai.broker.instrument_master import KiteInstrumentMaster
from optionedge_ai.contracts.enums import OptionType, OrderType, TradingMode, TransactionType
from optionedge_ai.contracts.models import EntrySignal, ExecutionPlan, OptionLeg, RiskRewardResult
from optionedge_ai.execution.lot_size_guard import DynamicLotSizeGuard, LotSizeSafetyError
from optionedge_ai.execution.order_plan_builder import OrderPlanBuilder


def _plan(qty: int, lot_size: int = 30, instrument: str = "BANKNIFTY") -> ExecutionPlan:
    legs = [
        OptionLeg(instrument, "2026-05-26", 55000, OptionType.CE, TransactionType.BUY, qty, 100.0, tradingsymbol="BANKNIFTY26MAY55000CE", exchange="NFO", instrument_token=1, lot_size=lot_size),
        OptionLeg(instrument, "2026-05-26", 55100, OptionType.CE, TransactionType.SELL, qty, 70.0, tradingsymbol="BANKNIFTY26MAY55100CE", exchange="NFO", instrument_token=2, lot_size=lot_size),
    ]
    return ExecutionPlan(
        mode=TradingMode.PAPER,
        strategy_name="bull_call_spread",
        instrument=instrument,
        legs=legs,
        order_type=OrderType.LIMIT,
        product="MIS",
        entry=EntrySignal(True, "MARKET", 0, 0, 0, None, "test"),
        risk_reward=RiskRewardResult(0, 0, 1.5, [], 0.5, 1.0, True, "test"),
    )


def test_banknifty_quantity_100_is_rejected_when_lot_size_is_30():
    result = DynamicLotSizeGuard().validate_plan(_plan(100, lot_size=30), mode="PAPER")
    assert not result.approved
    assert result.reason_code == "INVALID_LOT_MULTIPLE"
    assert "multiple of broker lot size 30" in result.reason_message


def test_valid_spread_quantity_reports_executable_qty_and_total_leg_qty_separately():
    result = DynamicLotSizeGuard().validate_plan(_plan(60, lot_size=30), mode="PAPER")
    assert result.approved
    assert result.approved_lots == 2
    assert result.lot_size == 30
    assert result.executable_quantity == 60
    assert result.total_leg_quantity == 120
    assert "diagnostic sum" in result.display_note


def test_order_plan_builder_refuses_invalid_broker_quantity():
    with pytest.raises(LotSizeSafetyError):
        OrderPlanBuilder().build(_plan(100, lot_size=30))


def test_instrument_master_resolves_current_lot_size_from_explicit_valid_cache(tmp_path):
    cache = tmp_path / "kite_instruments.csv"
    cache.write_text(
        "instrument_token,exchange_token,tradingsymbol,name,last_price,expiry,strike,tick_size,lot_size,instrument_type,segment,exchange\n"
        "1,1,NIFTY26JUN25000CE,NIFTY,0,2099-06-25,25000,0.05,75,CE,NFO-OPT,NFO\n",
        encoding="utf-8",
    )
    master = KiteInstrumentMaster(str(cache))
    assert master.load_from_cache() > 0
    lot = master.resolve_lot_size("NIFTY", exchange="NFO")
    assert lot and lot > 0
    assert lot == master.lot_size_snapshot("NIFTY", exchange="NFO")["lot_size"]


def test_instrument_master_missing_cache_is_readiness_failure_without_fake_data(tmp_path):
    master = KiteInstrumentMaster(str(tmp_path / "missing_kite_instruments.csv"))
    readiness = master.readiness()
    assert not readiness.approved
    assert readiness.status == "MISSING"
    assert master.records == []
    assert "Refresh Zerodha Instruments" in readiness.reason
