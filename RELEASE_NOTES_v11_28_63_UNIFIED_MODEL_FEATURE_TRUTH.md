# OptionEdge_AI v11.28.63 — Unified Model / AI Feature Truth

## Purpose
This patch adds the next reliability-hardening layer in the Unified Truth architecture: **MODEL_FEATURE_TRUTH**.

The goal is to make every AI/prediction decision replayable. If the dashboard says an AI/prediction layer was bullish, bearish, supportive, risky or low-confidence, the exact model and feature evidence behind that statement must be preserved under the same truth contract used by decision-making, dashboard, Excel/report, alerts and audit.

## Implemented

- Added `optionedge_ai/unified_truth/unified_model_feature_truth.py`.
- Added first-class truth layer: `MODEL_FEATURE_TRUTH`.
- Added central `UnifiedModelFeatureTruthAuthority`.
- Preserves decision-grade AI/prediction evidence:
  - `model_version`
  - `model_name`
  - `model_family`
  - `feature_snapshot_id`
  - `feature_set_version`
  - `feature_source`
  - `feature_count`
  - `feature_hash`
  - `input_data_quality`
  - `prediction_direction`
  - `prediction_confidence`
  - `prediction_reason`
  - `model_staleness`
  - `model_age_seconds`
  - `model_drift_status`
  - `replay_ready`
  - `audit_preserved`

## Safety behavior

- If AI/prediction output is decision-grade and replay-critical fields are missing, it is marked:
  - `MODEL_FEATURE_MISSING`
  - `MODEL_INPUT_QUALITY_FAILED`
  - `MODEL_STALE`
  - `MODEL_DRIFT_WARNING`
  - `MODEL_FEATURE_PARTIAL`
- Hard Enforcement now includes `MODEL_FEATURE_TRUTH` as a required pre-order layer.
- Non-AI/legacy directional rows are marked `MODEL_NOT_APPLICABLE` and do not fabricate missing AI-feature contracts.
- No fake/dummy model or feature records are created.

## Central publish/read integration

- `LogRouter` stamps and mirrors model-feature truth for AI/prediction rows.
- Added central categories:
  - `unified_model_feature_truth`
  - `unified_model_feature_status`
  - `unified_model_feature_violations`
  - `unified_published_model_feature_truth`
- Central Read Mode now includes `MODEL_FEATURE_TRUTH`.
- Central Publish Mode classifies model/feature evidence into `MODEL_FEATURE_TRUTH`.

## Dashboard / Excel

- Unified Truth Hub dashboard now includes:
  - Unified Model / AI Feature Truth
  - Model / Feature Violations
- Excel export now includes:
  - Unified Model Feature
  - Unified Model Violations
  - Unified Model Feature Layer

## Preserved

- Existing PAPER/LIVE flow preserved.
- Existing broker/risk/data-truth/governance/kill-switch/human override gates preserved.
- Existing dashboard global CSS/look-and-feel untouched.
- `config/app_config.yaml` unchanged.
- `.vscode/launch.json` preserved.

## Validation

- Python compile passed.
- New v11.28.63 model-feature truth tests passed.
- Full regression passed: `230 passed, 1 warning`.
