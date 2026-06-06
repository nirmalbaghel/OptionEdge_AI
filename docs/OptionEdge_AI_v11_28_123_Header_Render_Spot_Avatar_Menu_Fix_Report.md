# OptionEdge_AI v11_28_123 Header Render + Spot Ticker + Avatar Menu Fix Report

## Summary
This patch fixes the dashboard-shell issues reported after v11_28_122:

1. The top header was forced into a two-row layout at normal desktop widths.
2. Dashboard showed `render is not defined` after page load/refresh.
3. Spot ticker remained in an unhelpful waiting/dash state when live market ticker truth was not yet published.
4. User avatar dropdown did not have a professional close mechanism and did not auto-hide on outside click / Escape.

This is a targeted dashboard shell/UI/JS fix only.

## Base ZIP Used
`OptionEdge_AI_v11_28_122_Final_Local_Dashboard_Shell_UAT_Evidence.zip`

## Files Changed
- `optionedge_ai/realtime_dashboard/html_page.py`
- `tests/test_v11_28_121_header_tooltip_scrollbar_browser_uat.py`
- `tests/test_v11_28_123_header_render_avatar_fix.py`
- `docs/OptionEdge_AI_v11_28_123_Header_Render_Spot_Avatar_Menu_Fix_Report.md`

## Root Cause Details

### 1. Top header came as two rows
v11_28_121 intentionally added a two-row header rule below 1700px:

```css
@media(max-width:1700px) {
  grid-template-areas: "left filters right" "status status status";
}
```

That prevented truncation, but visually it made the dashboard look less professional. v11_28_123 keeps the compact header, but overrides the two-row rule with a single-row compact layout using smaller chips, tighter gaps, and controlled grid widths.

### 2. `render is not defined`
The dashboard startup/refresh path still called `render()`:

```javascript
refreshAll() -> render()
qNode.addEventListener('input', render)
toggleTheme() -> render()
```

But the root `function render()` was missing from the latest dashboard HTML. The page therefore failed before several header/status sections could refresh.

v11_28_123 restores a safe root render orchestrator with section-level `safeRun()` calls so one page renderer failure does not break the entire dashboard shell.

### 3. Spot ticker not loading clearly
The ticker renderer only displayed a dash-like state when price data was unavailable. That made it look broken even when the dashboard was honestly waiting for published market ticker truth.

v11_28_123 adds explicit ticker value helpers and displays:

- `Waiting` when no price is published yet.
- `Run scan` when source is `WAITING_FOR_LIVE_SCAN`.
- Normal formatted spot/change when published ticker truth exists.

No fake spot value is generated.

### 4. Avatar menu close behavior incomplete
The avatar dropdown previously toggled open, but had no close button and no professional auto-hide behavior.

v11_28_123 adds:

- Close button inside avatar menu.
- Click-outside auto-hide.
- Escape key close.
- Event propagation guard so clicking inside the menu does not accidentally close it.

## Safety Confirmation
- Trading engine changed: NO
- Strategy logic changed: NO
- Broker/Kite integration changed: NO
- Telegram sending changed: NO
- Risk gates changed: NO
- Order execution changed: NO
- Market decision logic changed: NO
- Dashboard data contracts changed: NO
- `config/app_config.yaml` architecture changed: NO
- `.vscode/launch.json` changed: NO
- RBAC/session behavior changed: NO
- Fake market data added: NO

## Verification Performed

### Static/Syntax Verification
- Python compile check: PASS
- Dashboard JS extracted and checked with `node --check`: PASS

### Tests Run
```text
python -m compileall -q optionedge_ai tests
```
PASS

```text
pytest focused dashboard shell/regression set
```
51 passed

Focused tests included:
- `test_v11_28_123_header_render_avatar_fix.py`
- `test_v11_28_122_final_dashboard_shell_manual_uat_contract.py`
- `test_v11_28_121_header_tooltip_scrollbar_browser_uat.py`
- `test_v11_28_120_header_tooltips_scrollbars.py`
- `test_v11_28_119_user_avatar_rbac_session_sync.py`
- `test_v11_28_118_single_config_profile_auth.py`
- `test_v11_28_117_header_time_chip_no_truncation.py`
- `test_v11_28_116_header_refresh_auto_toggle.py`
- `test_v11_28_115_guidance_alert_layout.py`
- `test_v11_28_114_sidebar_scroll_group_uniformity.py`
- `test_v11_28_113_dashboard_load_sidebar_header_fix.py`

## Browser Verification Limitation
A full user-machine Windows Chrome/Edge UAT still must be verified locally because this environment cannot control the user's Windows browser. This patch addresses the confirmed source-level root causes and adds automated contract coverage.

## Phase Completion Verification Checklist

| Requirement | Status | Evidence |
|---|---:|---|
| Restore single-row compact top header | COMPLETE | v11_28_123 CSS block in `html_page.py` |
| Remove `render is not defined` root cause | COMPLETE | `function render()` restored in `html_page.py`; JS syntax check PASS |
| Keep section render failures isolated | COMPLETE | `safeRun()` used inside root render orchestrator |
| Improve spot ticker waiting behavior | COMPLETE | `oeTickerValue`, `oeIsMissingTickerValue`, explicit `Waiting` / `Run scan` states |
| Keep no-fake-data policy | COMPLETE | No fake spot value generated; waiting state remains honest |
| Add avatar menu close button | COMPLETE | `oeUserMenuClose` markup and CSS |
| Add click-outside / Escape close behavior | COMPLETE | `oeCloseUserMenu`, document click and keydown handlers |
| Preserve trading/risk/broker logic | COMPLETE | Only dashboard HTML/tests/report changed |
| Preserve `.vscode/launch.json` | COMPLETE | File not modified |
| Regression tests | COMPLETE | 51 focused tests passed |

## Local UAT Steps
1. Use VS Code profile: `OptionEdge_AI - ADMIN Direct Dashboard + Auto PAPER Scan`.
2. Open dashboard in Chrome/Edge.
3. Confirm header remains single-row at 1366px, 1600px, and 1920px.
4. Confirm no `render is not defined` alert appears after refresh.
5. Confirm spot ticker shows real value when live ticker truth exists; otherwise it shows honest `Waiting`/`Run scan` state.
6. Click avatar menu, then close with:
   - Close button
   - Outside click
   - Escape key
7. Confirm no nested page/card scrollbars except intentional table scrolls.

## Next Task Prompt
You are working on OptionEdge_AI v11_28_123. Perform a real Windows Chrome/Edge visual verification on the user's machine at 1366px, 1600px, and 1920px using the ADMIN Direct Dashboard + Auto PAPER Scan profile. Verify the top header is single-row and professional, no `render is not defined` error appears, spot ticker loads real published ticker truth or honest Waiting/Run scan state, avatar menu closes by close button/outside click/Escape, RBAC avatar identity remains correct, and no unnecessary nested page/card scrollbars appear across Command Center, Trading War Room, Alert Center, Dashboard Guidance, Production Readiness, User Management, Option Chain Pro, Decision Truth Journey, and Runtime Control. Fix only confirmed dashboard shell CSS/JS/layout issues. Do not modify trading engines, strategy logic, broker/Kite integration, Telegram sending, risk gates, order execution, market decision logic, dashboard data contracts, single config/app_config.yaml architecture, RBAC/session behavior, or .vscode/launch.json. Preserve no-fake-data behavior, selected-symbol filtering, and institutional dark terminal design. After completing one task, the assistant/development agent must automatically provide a detailed next-task prompt without any if, but, or conditional wording.
