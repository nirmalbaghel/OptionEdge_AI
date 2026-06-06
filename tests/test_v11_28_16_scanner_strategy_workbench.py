
from optionedge_ai.scanner.strategy_workbench import ScannerStrategyWorkbench, PrebuiltScannerLibrary


def test_prebuilt_scanner_library_has_small_capital_and_fakeout_templates():
    rows = PrebuiltScannerLibrary().rows()
    names = {r["name"] for r in rows}
    assert "Small Capital Safe Setup" in names
    assert "Fakeout Risk Scanner" in names
    assert any("VWAP" in r["name"] for r in rows)


def test_workbench_dashboard_pages_are_complete():
    wb = ScannerStrategyWorkbench()
    pages = wb.build_dashboard_pages(
        instrument="BANKNIFTY",
        decisions=[{"instrument":"BANKNIFTY","status":"REJECTED","final_direction":"BULLISH","trade_quality_score":66,"mtf_gate_score":62,"human_explanation":"Entry confirmation missing"}],
        candidates=[{"selected_strategy":"bull_call_spread","final_trade_score":81,"trade_quality_score":76,"risk_type":"DEFINED_RISK","eligibility_status":"CANDIDATE"}],
        chart_events=[],
        predictions=[],
        scanner_events=[],
        backtest_reports=[],
        trades=[],
        data={},
    )
    for key in ["live_market_scanner", "prebuilt_scanner_library", "custom_scanner_builder", "technical_summary", "strategy_discovery", "strategy_builder_backtest", "virtual_deployment", "telegram_actionable_execution", "backtest_result_table", "scanner_to_trade_workflow"]:
        assert key in pages
    assert pages["strategy_discovery"]["best"][0]["strategy"] == "bull_call_spread"
    assert pages["telegram_actionable_execution"]["preview"]
