# OptionEdge_AI v11_28_120 Header Tooltip + Scrollbar UAT Fix Report

## Summary
Implemented the final dashboard-shell polish requested after v11_28_119:

- Added dynamic tooltips for every top-header control and status chip.
- Added an advanced Spot ticker tooltip with detailed market/runtime/truth context.
- Ensured Spot tooltip details refresh on every dashboard refresh.
- Added page-shell scrollbar polish to avoid unnecessary horizontal/nested scrollbars while preserving intentional table scrolling.

## Exact base ZIP used
`OptionEdge_AI_v11_28_119_User_Avatar_RBAC_Session_Rights_Sync.zip`

## Files changed
- `optionedge_ai/realtime_dashboard/html_page.py`
- `tests/test_v11_28_120_header_tooltips_scrollbars.py`
- `docs/OptionEdge_AI_v11_28_120_Header_Tooltip_Scrollbar_UAT_Fix_Report.md`

## Header tooltip behavior
The dashboard header now refreshes tooltip text during `updateGlobalHeaderStatus()`.

Dynamic tooltip hooks added for:

- Symbol filter
- Mode filter
- Spot ticker
- Regime
- Mode
- Data Truth
- Broker Truth
- Auth
- Scan
- Kite
- Refresh
- Time
- Auto-refresh toggle
- Manual refresh button
- Export button
- Theme button
- Siren/settings button
- Notification bell
- User/avatar chip

## Advanced Spot ticker tooltip
The Spot ticker tooltip now includes:

- Symbol
- Spot / last price
- Change
- Change percentage
- Open
- High
- Low
- Previous close
- Volume
- Market regime
- Dashboard mode
- Data Truth
- Broker Truth
- Auth mode
- Scan state
- Kite status
- Last refresh timestamp

The tooltip is rebuilt on each dashboard refresh from the latest `summary.selected_market_ticker`, dashboard truth, broker truth, runtime profile, and selected filter state.

## Scrollbar cleanup
Added shell-level CSS/JS safeguards:

- `main`, `.content`, `.page`, `.registryPage`, and `.registryContent` use `overflow-x:hidden`.
- Page sections use `overflow-y:visible` to avoid nested panel scrollbars.
- Cards/panels avoid unnecessary internal scrollbars.
- `.tableWrap` and known data-table wrappers retain `overflow:auto` because wide tables require intentional scroll.

This means horizontal scrolling remains available where it is needed for data tables, but random page/card-level scrollbars should not appear.

## Safety
- Trading engine changed: NO
- Strategy logic changed: NO
- Broker/Kite execution changed: NO
- Order execution changed: NO
- Telegram sending changed: NO
- Risk gates changed: NO
- LIVE safety changed: NO
- Fake runtime/market data added: NO
- `.vscode/launch.json` changed: NO
- Secrets exposed in tooltip/report: NO

## Tests added
- `tests/test_v11_28_120_header_tooltips_scrollbars.py`

## Tests run

```text
python -m compileall -q optionedge_ai tests
PASS
```

```text
PYTHONPATH=. pytest -q tests/test_v11_28_120_header_tooltips_scrollbars.py tests/test_v11_28_119_user_avatar_rbac_session_sync.py tests/test_v11_28_117_header_time_chip_no_truncation.py
14 passed
```

```text
PYTHONPATH=. pytest -q tests/test_v11_28_118_single_config_profile_auth.py tests/test_v11_28_116_header_refresh_auto_toggle.py tests/test_v11_28_115_guidance_alert_layout.py tests/test_v11_28_114_sidebar_scroll_group_uniformity.py tests/test_v11_28_113_dashboard_load_sidebar_header_fix.py tests/test_v11_28_110_zone_oi_visual_qa.py tests/test_v11_28_111_sidebar_accordion.py tests/test_v11_28_112_login_runtime_broker_token_flow.py
44 passed
```

Focused observed total: `58 passed`.

## Browser/manual verification
Not performed in a live browser session in this environment. The implementation is source-level verified by HTML/JS/CSS tests and compile checks. Real browser UAT should still verify hover behavior at 1366px/1600px/1920px.

## Phase completion verification checklist

| Requirement | Status | Evidence |
|---|---:|---|
| Add top-header tooltips | COMPLETE | `oeUpdateHeaderTooltips()` in `html_page.py` |
| Advanced Spot ticker tooltip | COMPLETE | `oeBuildSpotTooltip()` in `html_page.py` |
| Tooltip details refresh on every dashboard refresh | COMPLETE | `updateGlobalHeaderStatus()` calls `oeUpdateHeaderTooltips(...)` |
| Auto-refresh tooltip updates ON/OFF state | COMPLETE | `oeUpdateHeaderTooltips()` and existing `updateAutoRefreshVisualState()` |
| Manual refresh updates tooltip values | COMPLETE | `refreshAll()` updates summary then calls render/header status flow |
| Avoid unnecessary page/card scrollbars | COMPLETE | v11_28_120 CSS + `oeNormalizeDashboardScrollbars()` |
| Preserve intentional table scrolling | COMPLETE | `.tableWrap` remains `overflow:auto` |
| No trading/risk/broker changes | COMPLETE | Only dashboard HTML/CSS/JS and tests changed |
| No `.vscode/launch.json` change | COMPLETE | File not modified |
| Browser hover UAT | NOT VERIFIABLE | Environment limitation; needs local browser check |

## Next-task prompt

```text
You are working on OptionEdge_AI v11_28_120. Perform a final real-browser dashboard shell UAT pass at 1366px, 1600px, and 1920px. Verify that every top-header chip/control has a useful tooltip, the Spot ticker tooltip shows detailed refreshed price/truth/runtime context, auto-refresh and manual refresh update tooltip details, TIME/REFRESH are not truncated, and no unnecessary nested scrollbars appear across all dashboard pages except intentional table scrolling. Fix only confirmed dashboard shell CSS/JS/layout/tooltip issues. Do not modify trading engines, strategy logic, broker/Kite integration, Telegram sending, risk gates, order execution, market decision logic, dashboard data contracts, single config/app_config.yaml architecture, or .vscode/launch.json. Preserve no-fake-data behavior, selected-symbol filtering, RBAC/session behavior, and institutional dark terminal design. After completing one task, the assistant/development agent must automatically provide a detailed next-task prompt without any if, but, or conditional wording.
```
