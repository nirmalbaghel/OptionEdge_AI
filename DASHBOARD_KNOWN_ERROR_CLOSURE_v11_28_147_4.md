# DASHBOARD KNOWN ERROR CLOSURE v11_28_147_4

## Error 1: Failed to fetch
- Status: frontend fetch wrapper now creates visible dashboard diagnostic text for failed `/api/live-chart` calls and existing dashboard showError remains active for `/api/summary`.
- Blank screen allowed: NO

## Error 2: min() arg is an empty sequence
- Status: dashboard read APIs use safe empty-array contracts; v147.2 side-effect tests passed.
- Chart snapshot write from dashboard refresh: disabled by contract and tested in prior v147.2 tests.

## Error 3: Live Chart Cockpit candle data missing
- Old error: `No candle data found for selected instrument/timeframe. Configure candle logging or connect dashboard to live snapshot candle store.`
- New behavior: structured `candle_diagnostics` and `institutional_diagnostic_panel`.
- Current status: NO_CANDLE_DATA
- Old generic message only: NO
- Fake OHLC generated: NO
- Recommended action: Enable candle logging or connect dashboard to a read-only live snapshot candle store.

## Test evidence
- `tests/test_v11_28_147_4_dashboard_known_error_closure.py`: PASS
- `tests/test_v11_28_147_4_live_chart_cockpit_candle_data_closure.py`: PASS