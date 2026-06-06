# OptionEdge_AI Market-Day Validation Pack v11.28.142

## Purpose and scope
This pack defines the safe PAPER-only validation workflow for the Phase 1-6 remediation cycle. It verifies truth consistency, latency evidence, executable bid/ask depth, async observability, MTF/expiry/context truth, and dashboard/report consistency using real market data while keeping LIVE orders disabled.

## Absolute safety rule
Do not run LIVE mode. Do not place real orders. This validation pack is for PAPER/dry-run validation only. LIVE readiness is NOT proven until safe PAPER market-day validation passes with real market data and the user separately authorizes any LIVE readiness review.

## Recommended VS Code launch profile
Use:

`OptionEdge_AI - Admin Direct Continuous Paper + Dashboard`

Expected args include PAPER runtime mode, dashboard enabled, admin-direct dashboard mode, trading war room landing page, and auto-start scan.

## Safe dry-run command guidance
Use the existing project launcher/profile rather than adding a new execution path. If running from CLI, use PAPER mode only and keep broker order placement disabled. Do not modify timeout values for this validation.

## Required log/truth fields
Collect and review these fields for NIFTY and BANKNIFTY:

- `raw_option_rows_cache_hit`
- `snapshot_provider.static_template_cache_ms`
- `option_quote_fetch_ms`
- `live_overlay_ms`
- `missing_depth_row_count`
- `decision_truth.trading_reason_code`
- `scan_health_truth.sla_status`
- `timeout_breach_source`
- `elapsed_breached`
- `watchdog_triggered`
- `post_decision_event_status`
- `entry_timing_status`
- `expiry_universe_status`
- `context_freshness_status`
- `selected_strategy_display`

## PASS / WARN / FAIL criteria

### PASS
- No fatal Python errors, tracebacks, or AttributeError.
- DecisionTruth and ScanHealthTruth are visible separately.
- DATA_UNSAFE and SLA_BREACHED can coexist without overwriting each other.
- No selected_strategy=None in user-facing dashboard/report/export rows.
- Risk NOT_EVALUATED is not shown as real zero capital.
- No LTP-as-bid/ask violation.
- Post-decision event status is visible and queue failures remain observability warnings only.

### WARN
- MTF entry timing is DEGRADED because one or more lower timeframes are unavailable.
- Expiry universe is SINGLE_EXPIRY_ONLY.
- Context freshness is PREVIOUS_AVAILABLE_ARCHIVE.
- Full-chain depth is partial while selected/ATM band is still safe.

### FAIL
- Timeout is shown as normal strategy NO_TRADE.
- DecisionTruth reason is overwritten by ScanHealthTruth.
- Dashboard/report/export hides DATA_UNSAFE or SCAN_TIMEOUT under a generic healthy value.
- selected_strategy=None appears in user-facing output.
- capital_available=0.0 is shown as real truth for NOT_EVALUATED risk.
- Any real LIVE order path is triggered.

## Before/after metrics template
| Metric | Before | After | PASS/WARN/FAIL | Notes |
|---|---:|---:|---|---|
| Total symbol scans | | | | |
| Normal scans | | | | |
| Slow scans | | | | |
| Breached scans | | | | |
| DATA_UNSAFE count | | | | |
| SCAN_TIMEOUT count | | | | |
| Missing depth rows | | | | |
| Decision/scan conflicts | | | | |
| Post-decision backpressure | | | | |
| MTF degraded count | | | | |
| Single-expiry-only count | | | | |

## Market-day evidence schema
Each validation record should include:

```json
{
  "decision_id": "...",
  "symbol": "NIFTY|BANKNIFTY",
  "decision_reason_code": "...",
  "scan_health_status": "OK|SLOW|BREACHED",
  "timeout_breach_source": "NONE|ELAPSED|WATCHDOG|BOTH",
  "missing_depth_row_count": 0,
  "entry_timing_status": "AVAILABLE|DEGRADED|UNAVAILABLE|SKIPPED_HOT_PATH",
  "expiry_universe_status": "COMPLETE|PARTIAL|SINGLE_EXPIRY_ONLY|UNAVAILABLE",
  "context_freshness_status": "CURRENT|PREVIOUS_AVAILABLE_ARCHIVE|STALE|UNAVAILABLE",
  "selected_strategy_display": "Blocked before strategy selection|...",
  "post_decision_event_status": "..."
}
```

## Closeout rule
Compile/tests and safe dry-run readiness are not the same as real market PAPER validation. LIVE readiness is NOT proven until safe PAPER market-day validation succeeds with real market data.
