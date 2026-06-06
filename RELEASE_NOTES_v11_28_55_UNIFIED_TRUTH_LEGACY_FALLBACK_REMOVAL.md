# OptionEdge_AI v11.28.55 — Unified Truth Legacy Fallback Removal Mode

## Purpose
This patch completes the phased Unified Truth migration after audit, central publish, central read and hard enforcement. It disables old/private/fallback data paths from being treated as shared truth.

## Implemented
- Added `UnifiedTruthLegacyFallbackPolicy`.
- Added `LEGACY_FALLBACK_REMOVAL_MODE`.
- Legacy/private/fallback rows are marked `DISABLED_VISIBLE_ONLY` when they are surfaced for dashboard/debug visibility.
- Fallback rows now carry explicit flags:
  - `execution_eligible = False`
  - `report_truth_eligible = False`
  - `dashboard_truth_eligible = False`
  - `audit_visible_only = True`
- Central read fallback candidates are no longer returned as substitute truth. They are returned only as disabled/audit-visible rows.
- Existing dashboard fallback panels still remain readable, but their rows are stamped as disabled from shared truth.
- Unified Truth Hub now includes:
  - Legacy Fallback Removal Mode
  - Disabled Legacy / Fallback Rows
- Excel export now includes:
  - Unified Legacy Fallback Removal
  - Unified Disabled Fallbacks

## Preserved
- Existing PAPER/LIVE flow remains unchanged.
- Existing hard enforcement remains the final pre-order central truth gate.
- Existing dashboard global CSS/look-and-feel is not modified.
- No fake or dummy data is added.
- `config/app_config.yaml` unchanged.
- `.vscode/launch.json` unchanged.

## Validation
- Python compile passed.
- Full regression passed: 204 passed, 1 warning.
- New legacy fallback removal tests passed.
