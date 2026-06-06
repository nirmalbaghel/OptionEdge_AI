from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / 'optionedge_ai' / 'realtime_dashboard' / 'html_page.py').read_text(encoding='utf-8')


def test_v11_28_122_all_top_header_controls_have_tooltip_update_hooks():
    expected = [
        'oeSymbolFilterLabel', 'instrument', 'oeModeFilterLabel', 'mode',
        'oeHeadSpotChip', 'oeHeadRegimeChip', 'oeHeadModeChip',
        'oeHeadDataTruthChip', 'oeHeadBrokerTruthChip', 'oeHeadAuthModeChip',
        'oeHeadScanStatusChip', 'oeHeadKiteStatusChip', 'oeHeadRefresh',
        'oeHeadClock', 'autoRefreshControl', 'oeManualRefreshBtn', 'oeExportBtn',
        'themeBtn', 'sirenBtn', 'oeNotificationBell', 'oeUserChip',
    ]
    assert 'function oeUpdateHeaderTooltips(ctx)' in HTML
    assert 'function oeSetTooltip(id,text)' in HTML
    for element_id in expected:
        assert f"oeSetTooltip('{element_id}'" in HTML


def test_v11_28_122_spot_tooltip_contains_refreshed_truth_runtime_context():
    assert 'function oeBuildSpotTooltip' in HTML
    for text in [
        'OptionEdge_AI Spot Ticker Detail', 'Spot / Last Price', 'Change %',
        'Open', 'High', 'Low', 'Previous Close', 'Volume', 'Market Regime',
        'Dashboard Mode', 'Data Truth', 'Broker Truth', 'Auth Mode',
        'Scan State', 'Kite Status', 'Last Refresh',
        'Tooltip refreshes on every dashboard refresh.',
    ]:
        assert text in HTML
    assert 'oeUpdateHeaderTooltips({ticker,spot,change,regime,dataTruth,brokerTruth,mode,authMode,scanStatus,kiteStatus,alerts,now})' in HTML


def test_v11_28_122_time_refresh_and_status_chips_are_protected_from_truncation():
    assert '@media(max-width:1700px)' in HTML
    assert 'grid-template-areas:"left filters right" "status status status"' in HTML
    assert 'grid-template-columns:minmax(158px,1.45fr) repeat(9,minmax(72px,.62fr))' in HTML
    assert '.oe-command-chip.refresh-chip,.oe-command-chip.time-chip{min-width:92px!important' in HTML
    assert '@media(max-width:1366px)' in HTML
    assert '.oe-command-chip.refresh-chip,.oe-command-chip.time-chip{min-width:90px!important' in HTML
    assert 'text-overflow:clip!important' in HTML


def test_v11_28_122_scrollbar_policy_limits_nested_scroll_to_intentional_tables():
    assert 'function oeNormalizeDashboardScrollbars()' in HTML
    assert "document.documentElement.style.overflowX='hidden'" in HTML
    assert "document.body.style.overflowX='hidden'" in HTML
    assert "document.querySelectorAll('.content,.page,.registryPage,.registryContent,main')" in HTML
    assert "document.querySelectorAll('.tableWrap').forEach" in HTML
    assert '.tableWrap,.proTable,.oe-chain-table-wrap{overflow:auto!important;}' in HTML


def test_v11_28_122_requested_uat_pages_are_registered_or_rendered():
    # These labels/page identifiers are used by the sidebar, page registry, or page renderers.
    expected_fragments = [
        'Trading War Room', 'Alert Center', 'Dashboard Guidance',
        'Production Readiness', 'User Management', 'Option Chain Pro',
        'Decision Truth Journey', 'Runtime Control', 'Options Command Center',
    ]
    missing = [fragment for fragment in expected_fragments if fragment not in HTML]
    assert not missing, f'Missing dashboard UAT fragments: {missing}'
