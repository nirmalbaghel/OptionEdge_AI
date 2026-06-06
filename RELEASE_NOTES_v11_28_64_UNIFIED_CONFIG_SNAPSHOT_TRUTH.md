# OptionEdge_AI v11.28.64 — Unified Config Snapshot Truth

## Objective
Freeze the runtime configuration that influenced every decision so dashboard, Excel/report, alerts, audit and replay explain trades using the same configuration that the decision engine actually used.

## Implemented
- Added `CONFIG_SNAPSHOT_TRUTH` as a first-class unified truth layer.
- Added `optionedge_ai/unified_truth/unified_config_snapshot_truth.py`.
- Added central `UnifiedConfigSnapshotAuthority`.
- Runtime decision-impacting configuration is hashed and snapshotted without exposing secrets.
- Covered configuration evidence:
  - active PAPER/LIVE mode
  - RR thresholds
  - probability threshold
  - capital/risk limits
  - expiry/option-chain quality thresholds
  - Telegram/alert policy hash
  - kill-switch status
  - strategy enabled/disabled flags
  - source config path/hash
- `LogRouter` stamps and mirrors config snapshot truth for shared rows.
- `UnifiedTruthHub` publishes config snapshot layer under the same `truth_id`.
- Central Read, Central Publish, Schema, Hard Enforcement and Legacy-Fallback layers now know `CONFIG_SNAPSHOT_TRUTH`.
- Dashboard Unified Truth Hub includes Config Snapshot Truth and violations.
- Excel export includes:
  - Unified Config Snapshot
  - Unified Config Violations
  - Unified Config Snapshot Layer
- No config file changes.
- No fake/dummy runtime values added.
- Existing PAPER/LIVE flow preserved.
- Existing dashboard global CSS/look-and-feel untouched.

## Validation
- Python compile passed.
- New config snapshot tests passed.
- Full regression passed: 234 passed, 1 warning.
