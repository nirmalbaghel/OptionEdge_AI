# Release Notes - v11_28_143 Final Document Crosscheck Remediation

Base: `OptionEdge_AI_v11_28_142_Dashboard_Report_Truth_Consistency_Market_Day_Validation_Pack_REVERIFIED.zip`

## Fixed

- Real broker/instrument-master expiry universe now flows from `LiveSnapshotProvider` into `DecisionPipeline` expiry truth.
- Dashboard truth adapter now preserves `context_freshness_truth.context_data_date`.
- Runtime validation summary now counts raw `selected_strategy=None` even when display normalization is safe.
- NOT_EVALUATED capital display handling is hardened for additional risk-not-evaluated variants.

## Tests

`105 passed in 3.13s`

## Safety

- No timeout threshold increase.
- No LTP-as-bid/ask fallback.
- No fake expiry universe.
- No real orders in tests.
- `.vscode/launch.json` preserved.
