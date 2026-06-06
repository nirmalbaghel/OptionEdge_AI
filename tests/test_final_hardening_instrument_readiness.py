from pathlib import Path

from optionedge_ai.broker.instrument_master import KiteInstrumentMaster

HEADER = "instrument_token,exchange_token,tradingsymbol,name,last_price,expiry,strike,tick_size,lot_size,instrument_type,segment,exchange\n"


def test_missing_instrument_cache_blocks_trading_readiness(tmp_path: Path):
    master = KiteInstrumentMaster(str(tmp_path / "missing.csv"))
    ready = master.assert_ready_for_trading("PAPER")
    assert not ready.approved
    assert ready.status == "MISSING"
    assert master.records == []


def test_empty_instrument_cache_blocks_trading_readiness(tmp_path: Path):
    path = tmp_path / "empty.csv"
    path.write_text(HEADER, encoding="utf-8")
    master = KiteInstrumentMaster(str(path))
    ready = master.assert_ready_for_trading("LIVE")
    assert not ready.approved
    assert ready.status == "EMPTY_OR_INVALID"
    assert master.records == []


def test_invalid_instrument_cache_blocks_without_fake_generation(tmp_path: Path):
    path = tmp_path / "invalid.csv"
    path.write_text(HEADER + "bad,bad,,,,,,,,,,\n", encoding="utf-8")
    master = KiteInstrumentMaster(str(path))
    ready = master.assert_ready_for_trading("PAPER")
    assert not ready.approved
    assert ready.records_loaded == 0
    assert master.resolve_lot_size("NIFTY") is None


def test_valid_instrument_cache_is_ready_and_data_driven(tmp_path: Path):
    path = tmp_path / "kite_instruments.csv"
    path.write_text(HEADER + "1,1,NIFTY99JUN25000CE,NIFTY,0,2099-06-25,25000,0.05,75,CE,NFO-OPT,NFO\n", encoding="utf-8")
    master = KiteInstrumentMaster(str(path))
    ready = master.assert_ready_for_trading("PAPER")
    assert ready.approved
    assert ready.status == "READY"
    assert master.resolve_lot_size("NIFTY") == 75
