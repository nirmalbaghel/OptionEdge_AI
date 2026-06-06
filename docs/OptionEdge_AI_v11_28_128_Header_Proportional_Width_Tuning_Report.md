# OptionEdge_AI v11_28_128 Header Proportional Width Tuning Report

## Summary
This patch fixes the header sizing issue reported after v11_28_127: once secondary chips moved out of the primary row, the Symbol and Mode dropdowns were still using old narrow forced-fit widths while the Spot ticker was allowed to occupy too much center space.

The fix is intentionally small and scoped only to dashboard header CSS/HTML behavior in `optionedge_ai/realtime_dashboard/html_page.py`.

## Base ZIP Used
`OptionEdge_AI_v11_28_127_Header_Primary_Secondary_No_Scrollbar_Fix.zip`

## User Requirement
Primary header still remains locked to:
- Sidebar/menu toggle
- Symbol selector
- Mode filter
- Spot ticker
- Refresh
- Time
- Action icons
- User avatar
- Secondary tray toggle

The user specifically reported that after freeing space, Symbol and Mode dropdown widths were too small, and Spot ticker did not need to be that wide.

## Root Cause
The v11_28_127 primary/secondary split correctly moved contextual chips to the secondary tray, but the older narrow responsive CSS rules still remained stronger for Symbol/Mode widths. At the same time, the Spot ticker column used flexible `1fr` behavior, so it absorbed too much of the newly available space.

## What Changed
Added a v11_28_128 CSS override block:

- Symbol dropdown made wider and readable.
- Mode dropdown made wider and readable.
- Filter group width increased proportionally.
- Spot ticker width bounded to a fixed professional width instead of over-expanding.
- Refresh and Time width preserved for readability.
- Responsive widths tuned separately for normal desktop, <=1500px, and <=1366px.

## Final Width Intent

### Standard desktop
- Symbol selector: 132px
- Mode selector: 92px
- Spot ticker: 252px
- Refresh: 82px
- Time: 82px

### <=1500px
- Symbol selector: 124px
- Mode selector: 86px
- Spot ticker: 228px
- Refresh: 74px
- Time: 74px

### <=1366px
- Symbol selector: 116px
- Mode selector: 82px
- Spot ticker: 214px
- Refresh: 68px
- Time: 68px

## Files Changed
- `optionedge_ai/realtime_dashboard/html_page.py`
- `tests/test_v11_28_128_header_width_balance.py`
- `docs/OptionEdge_AI_v11_28_128_Header_Proportional_Width_Tuning_Report.md`

## Files Intentionally Not Changed
- `.vscode/launch.json`
- `config/app_config.yaml`
- Trading engines
- Strategy modules
- Broker/Kite modules
- Telegram modules
- Risk gates
- Order execution modules
- RBAC/session Python modules
- Dashboard data contracts

## Tests Added
- `tests/test_v11_28_128_header_width_balance.py`

Coverage:
- v128 marker exists.
- Symbol/Mode dropdown widths are no longer tiny.
- Spot ticker is bounded and does not over-expand.
- v127 primary/secondary split remains preserved.

## Tests Run

```text
python -m compileall -q optionedge_ai tests
PASS

PYTHONPATH=. pytest -q tests/test_v11_28_128_header_width_balance.py tests/test_v11_28_127_header_primary_secondary_avatar_scroll.py
10 passed

PYTHONPATH=. pytest -q \
  tests/test_v11_28_119_user_avatar_rbac_session_sync.py \
  tests/test_v11_28_118_single_config_profile_auth.py \
  tests/test_v11_28_117_header_time_chip_no_truncation.py \
  tests/test_v11_28_116_header_refresh_auto_toggle.py \
  tests/test_v11_28_115_guidance_alert_layout.py \
  tests/test_v11_28_114_sidebar_scroll_group_uniformity.py \
  tests/test_v11_28_113_dashboard_load_sidebar_header_fix.py \
  tests/test_v11_28_112_login_runtime_broker_token_flow.py \
  tests/test_v11_28_111_sidebar_accordion.py \
  tests/test_v11_28_110_zone_oi_visual_qa.py
54 passed
```

Total focused observed: **64 passed**.

## Safety Verification

| Area | Status | Evidence |
|---|---:|---|
| Trading engine untouched | COMPLETE | No trading module changed |
| Strategy logic untouched | COMPLETE | No strategy module changed |
| Broker/Kite untouched | COMPLETE | No broker module changed |
| Telegram untouched | COMPLETE | No Telegram module changed |
| Risk gates untouched | COMPLETE | No risk module changed |
| Order execution untouched | COMPLETE | No execution module changed |
| RBAC/session logic untouched | COMPLETE | No auth Python module changed |
| config/app_config.yaml unchanged | COMPLETE | byte comparison unchanged |
| .vscode/launch.json unchanged | COMPLETE | byte comparison unchanged |
| Fake data added | COMPLETE | No fake ticker/value logic added |

## Manual UAT Checklist
Run `OptionEdge_AI - ADMIN Direct Dashboard + Auto PAPER Scan` and verify at 1366px, 1600px, and 1920px:

- Symbol dropdown is readable and not tiny.
- Mode dropdown is readable and not tiny.
- Spot ticker is not unnecessarily huge.
- Refresh and Time remain readable.
- Header remains single-row and professional.
- Secondary tray behavior from v127 is unchanged.
- Avatar dropdown behavior from v127 is unchanged.

## Phase Completion Verification

| Requirement | Status | Evidence |
|---|---:|---|
| Increase Symbol dropdown width | COMPLETE | `html_page.py` v128 CSS block |
| Increase Mode dropdown width | COMPLETE | `html_page.py` v128 CSS block |
| Reduce/bound Spot ticker width | COMPLETE | `html_page.py` v128 CSS block |
| Keep primary/secondary split | COMPLETE | `test_v11_28_128_header_width_balance.py` |
| Do not touch unrelated modules | COMPLETE | file-level scope + config/vscode compare |
| Browser visual UAT on user machine | NOT VERIFIABLE | Requires user Windows Chrome/Edge environment |
