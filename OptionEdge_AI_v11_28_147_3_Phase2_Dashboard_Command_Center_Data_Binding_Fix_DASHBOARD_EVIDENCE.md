# OptionEdge_AI v11_28_147_3 — Dashboard Evidence Report

## Problem evidence
User-provided `/api/dashboard/visibility-health` showed:
- `status = VISIBLE_DATA_AVAILABLE`
- data rows existed across many categories
- database and CSV logs existed

User-provided `/api/summary` showed:
- `dashboard_truth_consistency.status = OK`
- `dashboard_visibility_health.status = VISIBLE_DATA_AVAILABLE`
- `tables.recent_decisions` had records
- `charts.scanner_opportunity_scores` had records
- `charts.decision_confidence_timeline` had records
- `charts.risk_control_counts` had records

But Command Center arrays were empty:
- `command_center.scanner_latest = []`
- `command_center.indicator_latest = []`
- `command_center.fusion_latest = []`
- `command_center.risk_latest = []`
- `command_center.observability_latest = []`

## Old mapping
The Trading War Room page had containers such as:
- `warRoomMarketContext`
- `warRoomDecisionTimeline`
- `warRoomStrategyConstruction`
- `warRoomExecutablePricing`
- `warRoomRiskStatus`

But no dedicated renderer populated those containers from `/api/summary` fallback data.

## New mapping
Added `CommandCenterDataBindingAdapter`:
- `scanner_latest` from `tables.recent_decisions`, `charts.scanner_opportunity_scores`, `charts.decision_confidence_timeline`
- `fusion_latest` from `tables.recent_decisions` and `dashboard_truth_consistency.truth_rows`
- `risk_latest` from `charts.risk_control_counts` and recent decisions
- `observability_latest` from scan-health fields and visibility health
- `indicator_latest` from real decision/scanner/quality context
- `next_actions` from rejection reason mapping
- `market_context` from `system_status`, `selected_market_ticker`, and latest decisions

## API evidence
New endpoint:
- `/api/dashboard/render-health`

Expected fields:
- `summary_api_ok`
- `visibility_health_status`
- `total_rows_loaded`
- `command_center_arrays_populated`
- `command_center_empty_arrays`
- `fallback_sources_available`
- `resolved_page_id`
- `render_risk`
- `recommended_action`

## UI evidence
Added `renderTradingWarRoomPage()` in `html_page.py`.
It renders:
- Market Context
- Option Chain Mini
- Regime & Volatility
- Key Levels explicit empty state
- Decision Journey Timeline
- Strategy Construction
- Executable Pricing Truth
- Risk Status
- Broker/Observability Truth
- Alerts
- Session Info
- Published Truth Notices

Blank screen risk is reduced because real fallback data is rendered when Command Center arrays are empty.

## Limitations
- Live browser verification cannot be performed in this sandbox.
- Full pytest did not complete before timeout.
- This patch does not fix `SCAN_TIMEOUT`; Phase 4 must optimize `snapshot_fetch` and related hot-path stages.
