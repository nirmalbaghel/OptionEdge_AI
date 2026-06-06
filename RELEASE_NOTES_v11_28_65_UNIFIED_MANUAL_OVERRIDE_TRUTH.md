# OptionEdge_AI v11.28.65 — Unified Manual Override Truth

Implemented on top of v11.28.64.

## Added
- First-class `MANUAL_OVERRIDE_TRUTH` layer.
- Central authority for manual approve/reject, mobile confirmation, kill-switch control events, manual commands and PAPER/LIVE mode changes.
- Records who/what triggered the override, override time, reason, affected trade/decision/order/broker order/position, and before/after state.
- Manual overrides are preserved under the same `truth_id` and cannot bypass data-truth, broker-truth, risk, protection, kill-switch or unified hard-enforcement gates.
- LogRouter stamping and mirror categories:
  - `unified_manual_override_truth`
  - `unified_manual_override_status`
  - `unified_manual_override_violations`
  - `unified_published_manual_override_truth`
- Central Publish / Central Read / Hard Enforcement support.
- Dashboard Unified Truth Hub panels for Manual Override / Human Control Truth.
- Excel export sheets for manual override truth and violations.

## Preserved
- Existing PAPER/LIVE flow.
- Existing dashboard global CSS/look-and-feel.
- Existing risk/data-truth/broker/governance/kill-switch gates.
- `config/app_config.yaml` unchanged.
- `.vscode/launch.json` preserved.
- No fake/dummy data.
