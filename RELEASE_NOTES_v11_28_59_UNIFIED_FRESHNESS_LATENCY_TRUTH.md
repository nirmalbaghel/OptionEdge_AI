# OptionEdge_AI v11.28.59 — Unified Freshness / Latency Truth

## Purpose
Institution-grade trading systems must not treat data as safe only because it exists. This patch adds centralized freshness and latency truth so decision-making, dashboard, Excel/report, alert and audit surfaces share the same age/staleness contract.

## Implemented

- Added first-class truth layer: `FRESHNESS_LATENCY_TRUTH`.
- Added `UnifiedFreshnessLatencyAuthority`.
- Every shared log row written through `LogRouter` is stamped with freshness/latency fields:
  - `latency_status`
  - `latency_action`
  - `latency_score`
  - `latency_reason`
  - `quote_age_ms`
  - `candle_age_sec`
  - `option_chain_age_sec`
  - `broker_position_age_sec`
  - `capital_snapshot_age_sec`
  - `order_status_age_sec`
  - `max_observed_age_ms`
  - `freshness_components_checked`
  - `freshness_components_stale`
  - `freshness_components_missing`
- Added central mirror categories:
  - `unified_freshness_latency_truth`
  - `unified_freshness_latency_status`
  - `unified_freshness_latency_violations`
  - `unified_published_freshness_latency_truth`
- Central Read Mode now includes `FRESHNESS_LATENCY_TRUTH`.
- Hard Enforcement Mode now requires `FRESHNESS_LATENCY_TRUTH` before PAPER/LIVE pre-order approval.
- Unified Truth Hub now publishes freshness/latency truth with the same `truth_id` as the rest of the decision chain.
- Dashboard Unified Truth Hub now shows:
  - Unified Freshness / Latency Truth
  - Freshness / Latency Violations
- Excel export now includes:
  - Unified Freshness Latency
  - Unified Freshness Violations

## Critical rule

`freshness failed = no execution`

If quote, candle, option-chain, broker-position, capital, or order-status data is stale or lacks required freshness evidence, it remains visible in dashboard/report/audit but must not silently approve trade execution.

## Safety

- Existing PAPER/LIVE flow preserved.
- Existing risk, broker, data-truth, kill-switch and governance gates remain final.
- Existing dashboard global CSS/look-and-feel untouched.
- No fake/dummy data added.
- `config/app_config.yaml` unchanged.
- `.vscode/launch.json` preserved.

## Validation

- Python compile passed.
- Freshness/latency truth tests passed.
- Unified truth regression subset passed.
- Full regression passed: 215 passed, 1 warning.
