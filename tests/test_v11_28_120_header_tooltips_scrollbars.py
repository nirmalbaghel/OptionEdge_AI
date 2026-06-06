from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "optionedge_ai" / "realtime_dashboard" / "html_page.py").read_text(encoding="utf-8")


def test_top_header_has_dynamic_tooltip_functions_for_all_command_items():
    assert "function oeSetTooltip" in HTML
    assert "function oeBuildSpotTooltip" in HTML
    assert "function oeUpdateHeaderTooltips" in HTML
    for hook in [
        "oeHeadSpotChip",
        "oeHeadRegimeChip",
        "oeHeadModeChip",
        "oeHeadDataTruthChip",
        "oeHeadBrokerTruthChip",
        "oeHeadAuthModeChip",
        "oeHeadScanStatusChip",
        "oeHeadKiteStatusChip",
        "oeHeadRefresh",
        "oeHeadClock",
        "autoRefreshControl",
        "oeManualRefreshBtn",
        "oeExportBtn",
        "themeBtn",
        "sirenBtn",
        "oeNotificationBell",
        "oeUserChip",
    ]:
        assert hook in HTML


def test_spot_ticker_tooltip_contains_advanced_truth_context_and_refreshes():
    assert "OptionEdge_AI Spot Ticker Detail" in HTML
    assert "Spot / Last Price" in HTML
    assert "Change %" in HTML
    assert "Market Regime" in HTML
    assert "Data Truth" in HTML
    assert "Broker Truth" in HTML
    assert "Kite Status" in HTML
    assert "Tooltip refreshes on every dashboard refresh" in HTML
    assert "oeUpdateHeaderTooltips({ticker,spot,change,regime,dataTruth,brokerTruth,mode,authMode,scanStatus,kiteStatus,alerts,now})" in HTML


def test_header_filter_and_controls_have_titles():
    assert 'id="oeSymbolFilterLabel" title="Selected symbol filter' in HTML
    assert 'id="oeModeFilterLabel" title="Trading mode filter' in HTML
    assert 'id="oeManualRefreshBtn"' in HTML
    assert 'id="oeExportBtn"' in HTML
    assert 'id="oeNotificationBell"' in HTML
    assert 'id="oeUserChip"' in HTML


def test_unnecessary_page_scrollbar_polish_keeps_table_scroll_intentional():
    assert "function oeNormalizeDashboardScrollbars" in HTML
    assert "main,.content,.page,.registryPage,.registryContent{max-width:100%;overflow-x:hidden!important}" in HTML
    assert ".page,.registryPage{overflow-y:visible!important}" in HTML
    assert ".tableWrap,.oe-zone-vis-page .tableWrap,.oe-chain-table-wrap{overflow:auto!important}" in HTML
    assert "document.documentElement.style.overflowX='hidden'" in HTML
    assert "document.querySelectorAll('.tableWrap').forEach" in HTML
