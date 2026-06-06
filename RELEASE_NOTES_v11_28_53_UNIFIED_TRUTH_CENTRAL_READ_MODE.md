# OptionEdge_AI v11.28.53 — Unified Truth Central Read Mode

## Purpose
This patch implements the consumer-side step after Central Publish Mode:

> Modules may calculate and centrally publish, but dashboard, Excel/report, alerts, audit, and decision-review surfaces must resolve the active `truth_id` and read the same unified truth snapshot instead of silently rebuilding private/fallback data.

## Implemented
- Added `UnifiedTruthCentralReadMode`.
- Resolves active `truth_id` per selected symbol.
- Builds central-read rows:
  - `unified_central_read_snapshot`
  - `unified_central_read_layers`
  - `unified_central_read_status`
  - `unified_central_read_contract`
- Dashboard Unified Truth Hub now shows Central Read Mode and layer contract tables.
- Excel export includes:
  - Unified Central Read
  - Unified Read Layers
  - Unified Read Contract
- Read mode is non-invasive and read-only for runtime trade flow.
- Missing critical layers remain visible as `MISSING_CENTRAL_READ_LAYER`; no dummy rows and no silent fallback.
- Existing dashboard CSS/look-and-feel remains untouched.
- PAPER/LIVE behavior remains the same.
- `config/app_config.yaml` unchanged.
- `.vscode/launch.json` preserved.

## Safety contract
- Central Publish Mode proves shared data was published centrally.
- Central Read Mode proves shared consumers can read the same central `truth_id`/layer set.
- Hard enforcement/removal of legacy fallback paths should be the next phase after reviewing central-read status.
