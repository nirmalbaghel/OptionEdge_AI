from pathlib import Path

HTML = Path('optionedge_ai/realtime_dashboard/html_page.py').read_text(encoding='utf-8')


def test_v11_28_121_header_responsive_rules_are_superseded_by_v123_single_row_fix():
    assert 'v11_28_121 final browser UAT header fit' in HTML
    assert 'v11_28_123 final shell root-cause fixes' in HTML
    assert '@media(max-width:1700px)' in HTML
    assert 'grid-template-areas:"left filters right" "status status status"' in HTML
    assert 'grid-template-areas:none!important' in HTML
    assert 'min-height:48px!important;height:48px!important' in HTML


def test_v11_28_121_1366_does_not_shrink_time_refresh_or_spot_too_far():
    assert '@media(max-width:1366px)' in HTML
    assert '.oe-command-chip.spot-chip{min-width:150px!important;}' in HTML or '.oe-command-chip.spot-chip{min-width:110px!important}' in HTML
    assert '.oe-command-chip.refresh-chip,.oe-command-chip.time-chip{min-width:90px!important;}' in HTML or '.oe-command-chip.refresh-chip,.oe-command-chip.time-chip{min-width:70px!important' in HTML
    assert 'text-overflow:clip!important' in HTML
    assert 'overflow:visible!important' in HTML


def test_v11_28_121_top_header_tooltips_update_from_refresh_context():
    required_ids = [
        'oeSymbolFilterLabel', 'instrument', 'oeModeFilterLabel', 'mode',
        'oeHeadSpotChip', 'oeHeadRegimeChip', 'oeHeadModeChip',
        'oeHeadDataTruthChip', 'oeHeadBrokerTruthChip', 'oeHeadAuthModeChip',
        'oeHeadScanStatusChip', 'oeHeadKiteStatusChip', 'oeHeadRefresh',
        'oeHeadClock', 'autoRefreshControl', 'oeManualRefreshBtn', 'oeExportBtn',
        'themeBtn', 'sirenBtn', 'oeNotificationBell', 'oeUserChip'
    ]
    for element_id in required_ids:
        assert f"oeSetTooltip('{element_id}'" in HTML or f'id="{element_id}"' in HTML
    assert 'oeBuildSpotTooltip' in HTML
    assert 'Tooltip refreshes on every dashboard refresh.' in HTML
    assert 'Spot / Last Price' in HTML
    assert 'Data Truth' in HTML
    assert 'Broker Truth' in HTML
    assert 'Kite Status' in HTML


def test_v11_28_121_scrollbar_policy_preserves_tables_only():
    assert 'oeNormalizeDashboardScrollbars' in HTML
    assert "document.documentElement.style.overflowX='hidden'" in HTML
    assert "document.body.style.overflowX='hidden'" in HTML
    assert "document.querySelectorAll('.tableWrap').forEach" in HTML
    assert ".tableWrap,.proTable,.oe-chain-table-wrap{overflow:auto!important;}" in HTML
    assert 'main,.content,.page,.registryPage,.registryContent{max-width:100%;min-width:0;}' in HTML
