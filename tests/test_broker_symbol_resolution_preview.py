from __future__ import annotations

from pathlib import Path

from optionedge_ai.broker.instrument_master import KiteInstrumentMaster
from optionedge_ai.broker.symbol_resolution_preview import BrokerSymbolResolutionPreviewService


def _write_instruments(path: Path, *, missing_pe: bool = False) -> None:
    rows = [
        "instrument_token,exchange_token,tradingsymbol,name,last_price,expiry,strike,tick_size,lot_size,instrument_type,segment,exchange",
    ]
    token = 1000
    for strike in (24950, 25000, 25050):
        for option_type in ("CE", "PE"):
            if missing_pe and strike == 25000 and option_type == "PE":
                continue
            token += 1
            rows.append(
                f"{token},{token},NIFTY26JUN{strike}{option_type},NIFTY,0,2026-06-25,{strike},0.05,75,{option_type},NFO-OPT,NFO"
            )
    path.write_text("\n".join(rows), encoding="utf-8")


def test_symbol_resolution_preview_uses_prebuilt_cached_universe(tmp_path) -> None:
    csv_path = tmp_path / "instruments.csv"
    _write_instruments(csv_path)
    master = KiteInstrumentMaster(str(csv_path))
    service = BrokerSymbolResolutionPreviewService(master)
    prebuilt = service.prebuild(("NIFTY", "BANKNIFTY"))
    assert prebuilt["heavy_resolution_in_hot_path"] is False
    preview = service.preview("NIFTY", spot_price=25010, strike_window=1)
    assert preview.readiness_state == "READY"
    assert preview.resolved_underlying == "NIFTY"
    assert preview.selected_expiry == "2026-06-25"
    assert preview.selected_atm == 25000
    assert preview.strike_spacing == 50
    assert len(preview.ce_symbols) == 3
    assert len(preview.pe_symbols) == 3
    assert preview.lot_size == 75
    assert preview.tick_size == 0.05
    assert preview.heavy_resolution_in_hot_path is False


def test_symbol_resolution_preview_reports_missing_leg_diagnostics(tmp_path) -> None:
    csv_path = tmp_path / "instruments.csv"
    _write_instruments(csv_path, missing_pe=True)
    master = KiteInstrumentMaster(str(csv_path))
    service = BrokerSymbolResolutionPreviewService(master)
    service.prebuild(("NIFTY",))
    preview = service.preview("NIFTY", spot_price=25010, strike_window=0)
    assert preview.readiness_state == "PARTIAL"
    assert "MISSING_PE:25000" in preview.missing_instrument_diagnostics


def test_symbol_resolution_preview_blocks_unsupported_symbol(tmp_path) -> None:
    csv_path = tmp_path / "instruments.csv"
    _write_instruments(csv_path)
    service = BrokerSymbolResolutionPreviewService(KiteInstrumentMaster(str(csv_path)))
    preview = service.preview("FINNIFTY", spot_price=1000)
    assert preview.readiness_state == "BLOCKED"
    assert "UNSUPPORTED_SYMBOL_PREVIEW_SCOPE" in preview.missing_instrument_diagnostics
