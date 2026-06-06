# OptionEdge_AI v11_28_113 Dashboard Load + Sidebar/Header Recovery Report

## Scope
This patch fixes confirmed dashboard UI/runtime issues seen in the uploaded screenshots:

- Browser banner: `Cannot read properties of null (reading 'value')`
- Collapsed sidebar flyout showing icons without readable text
- Expanded sidebar group text wrapping vertically / looking broken
- Header filter labels cramped at 1366px (`SYMB`, `MOD` looking broken)
- Search input and sidebar layout polish

Dashboard-only patch. No trading engine, strategy, broker/Kite, Telegram, risk gate, order execution, or live-order behavior was changed.

## Root Cause Findings

### 1. Null `.value` dashboard crash
`html_page.py` generated JavaScript with multiple direct DOM value reads such as:

- `$('q').value`
- `$('instrument').value`
- `$('mode').value`
- `$('start').value`
- `$('end').value`
- backtest/replay optional controls `.value`

When a page/layout variant did not contain one of these controls, dashboard load could throw:

```text
Cannot read properties of null (reading 'value')
```

### 2. Collapsed sidebar flyout text hidden
Older collapsed sidebar CSS contained broad rules hiding spans inside nav buttons. This made collapsed sidebar flyouts show mostly icons/blank rows instead of professional text labels.

### 3. Expanded sidebar group text wrapping vertically
Compact sidebar CSS and limited width allowed group label text to wrap/break, causing the group heading to appear vertically/childish.

### 4. Top header labels cramped
At 1366px, text labels before the Symbol/Mode dropdowns had too little width and wrapped/truncated badly.

## Files Changed

- `optionedge_ai/realtime_dashboard/html_page.py`
- `tests/test_v11_28_113_dashboard_load_sidebar_header_fix.py`
- `docs/OptionEdge_AI_v11_28_113_Dashboard_Load_Sidebar_Header_Fix_Report.md`

## Implementation Summary

### JavaScript safety
Added safe helpers:

```javascript
const domValue=(id,fallback='')=>{const el=$(id);return el?el.value:fallback};
const setDomValue=(id,value)=>{const el=$(id);if(el)el.value=value};
```

Replaced direct nullable `.value` reads with `domValue(...)` and optional assignments with `setDomValue(...)`.

### Sidebar flyout recovery
Added final CSS recovery block:

- Restores `.navItemText` visibility in collapsed flyout
- Restores `.navItemIcon` visibility
- Fixes flyout width
- Prevents group labels from wrapping vertically
- Keeps collapsed rail group labels hidden while flyout item labels remain visible

### Header compact recovery
- Hides wrapping text labels before Symbol/Mode select at laptop width
- Keeps the select boxes visible and compact
- Reduces header filter width pressure at 1366px

### Error banner placement
- Ensures `.err` banner uses full content width and does not create broken partial red blocks.

## Tests Added

`tests/test_v11_28_113_dashboard_load_sidebar_header_fix.py`

Covers:

- No direct nullable `$('...').value` access remains
- Optional controls use safe setters
- Collapsed sidebar flyout text/icons are restored
- Expanded sidebar group text cannot wrap vertically
- Header filters do not show broken wrapping labels
- Browser smoke test confirms no `null.value` page error and collapsed flyout item text is visible

## Tests Run

```text
python -m compileall -q optionedge_ai tests
PASS

PYTHONPATH=. pytest -q tests/test_v11_28_113_dashboard_load_sidebar_header_fix.py
6 passed

PYTHONPATH=. pytest -vv tests/test_v11_28_111_sidebar_accordion.py
4 passed

PYTHONPATH=. pytest -q tests/test_v11_28_112_login_runtime_broker_token_flow.py
4 passed

PYTHONPATH=. pytest -vv tests/test_v11_28_110_zone_oi_visual_qa.py
12 passed

PYTHONPATH=. pytest -q tests/test_v11_28_109_zone_oi_dashboard_visibility.py
4 passed

PYTHONPATH=. pytest -q tests/test_v11_28_108_sidebar_header_login_ux_recovery.py
7 passed
```

Total observed focused tests: **37 passed**.

A combined multi-file pytest invocation intermittently timed out in the sandbox after printing progress dots, so tests were executed and verified in focused chunks.

## Safety Verification

| Area | Status |
|---|---|
| Trading engine changed | NO |
| Strategy logic changed | NO |
| Broker/Kite changed | NO |
| Telegram sending changed | NO |
| Risk gates changed | NO |
| Order execution changed | NO |
| Fake runtime data added | NO |
| `.vscode/launch.json` changed | NO |
| Dashboard-only UI/JS/CSS fix | YES |

## Completion Verification Checklist

| Requirement | Status | Evidence |
|---|---|---|
| Fix `Cannot read properties of null (reading 'value')` | COMPLETE | `domValue`, `setDomValue`, no direct `$('...').value` remains; browser test |
| Collapsed sidebar flyout must show text and icons | COMPLETE | final CSS recovery block; browser test |
| Expanded sidebar group labels must not wrap vertically | COMPLETE | nowrap/ellipsis CSS for `.navGroupLabel` and `.navGroupText` |
| Header Symbol/Mode labels should not look broken at 1366px | COMPLETE | header filter CSS hides wrapping label text and keeps selects compact |
| Preserve institutional dark design | COMPLETE | only final recovery CSS added on top of existing theme |
| Preserve no-fake-data behavior | COMPLETE | no data generation changed |
| Preserve broker/trading safety | COMPLETE | no trading/broker modules changed |
| Preserve previous sidebar accordion behavior | COMPLETE | v11_28_111 tests pass |
| Preserve login/runtime flow | COMPLETE | v11_28_112 tests pass |

## Local Verification Steps

1. Extract the ZIP.
2. Run the dashboard server using the existing VS Code launch profile or command.
3. Open `http://127.0.0.1:<port>/`.
4. Verify no yellow/red dashboard banner shows `Cannot read properties of null (reading 'value')`.
5. Collapse sidebar and hover/click a group icon.
6. Verify flyout menu shows both icons and readable page labels.
7. Expand sidebar.
8. Verify group labels are horizontal, compact, and professional.
9. Check at 1366px width that Symbol/Mode filters do not display broken wrapped labels.

## Next Task Prompt

You are working on OptionEdge_AI v11_28_113. Perform a focused browser-level dashboard regression pass after real dashboard server startup at 1366px, 1600px, and 1920px. Verify that the dashboard loads without JavaScript errors, sidebar expanded/collapsed/flyout behavior works, sidebar search works, header filters remain compact, login/direct-admin flows still work, and all Zone/OI pages remain accessible. Fix only confirmed dashboard UI/JS/CSS route issues. Do not modify trading engines, strategy logic, broker/Kite integration, Telegram sending, risk gates, order execution, or market decision logic. Preserve .vscode/launch.json, no-fake-data behavior, selected-symbol filtering, and the institutional dark terminal design. After completing one task, the assistant/development agent must automatically provide a detailed next-task prompt without any if, but, or conditional wording.
