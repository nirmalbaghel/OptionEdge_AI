# OptionEdge_AI v11.28.115 Guidance/Readiness/Alert Page Render Fix Report

## Scope
Dashboard UI-only fix on top of v11.28.114.

## Confirmed Issues
1. Production Readiness and Dashboard Guidance pages could appear blank because their renderers returned an inner `<section class="page">`. The registry wrapper also creates an outer `.page`, and dashboard JS/CSS hides every `.page` except the active outer route. This made the inner content hidden.
2. Alert Center top summary rendered like a plain/raw text block instead of compact institutional cards because the renderer used unstylized `dtj*` classes not covered by the current shell.

## Root Fixes
- Changed Dashboard Guidance inner section class to `registryContent dashboardGuidePage`.
- Changed Production Readiness inner section class to `registryContent productionReadinessPage`.
- Reworked Alert Center renderer to use existing `title`, `proPanel`, `card`, `grid`, `pill`, `tableWrap`, `emptyState` patterns.
- Added small CSS guard for registry content visibility and Alert Center compact layout.
- Preserved sidebar/header/login behavior and v11.28.114 sidebar scroll fixes.

## Files Changed
- `optionedge_ai/realtime_dashboard/page_renderers/dashboard_guidance_page.py`
- `optionedge_ai/realtime_dashboard/page_renderers/production_readiness_page.py`
- `optionedge_ai/realtime_dashboard/page_renderers/alert_center_page.py`
- `optionedge_ai/realtime_dashboard/html_page.py`
- `tests/test_v11_28_115_guidance_alert_layout.py`

## Safety
- Trading engines changed: NO
- Strategy logic changed: NO
- Broker/Kite integration changed: NO
- Telegram sending changed: NO
- Risk gates changed: NO
- Order execution changed: NO
- Fake runtime data added: NO
- `.vscode/launch.json` changed: NO

## Tests Run
See chat response for exact commands/results.

## Completion Verification
| Requirement | Status | Evidence |
|---|---|---|
| Dashboard Guidance page not blank | COMPLETE | `dashboard_guidance_page.py`, `test_dashboard_guidance_inner_content_is_not_hidden_page` |
| Production Readiness page not blank | COMPLETE | `production_readiness_page.py`, `test_production_readiness_inner_content_is_not_hidden_page` |
| Alert Center red-mark raw layout improved | COMPLETE | `alert_center_page.py`, `test_alert_center_uses_professional_card_layout_not_raw_hero` |
| No engine behavior change | COMPLETE | Only realtime dashboard render/CSS/test files changed |
| No fake alert data | COMPLETE | Empty states explicitly say dashboard did not fabricate values |
