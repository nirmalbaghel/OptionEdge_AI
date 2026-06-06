# RELEASE NOTES - OptionEdge_AI v11_28_137

## Phase
Phase 1 - Unified Snapshot Truth + Static/Live Option Row Cache Root Fix

## Summary
This patch fixes the raw option row cache root design problem by replacing the spot-sensitive short-lived full live-row cache with a stable static option-template cache and fresh live quote overlay.

## Key Changes
- Added stable `OptionStaticTemplateKey`.
- Added immutable `OptionStaticContract` template model.
- Added `LiveQuoteOverlay` model.
- Refactored `LiveSnapshotProvider._build_rows_from_master_and_quote()` to:
  - cache static contract metadata;
  - fetch fresh option quotes every scan;
  - overlay live fields without caching live quote truth;
  - add child-stage telemetry for snapshot root-cause analysis.
- Added Phase 1 remediation tests.

## Safety Notes
- No fake/dummy data added.
- LTP is not used as fake bid/ask.
- PAPER/LIVE decision path is preserved because the existing `LiveSnapshotProvider` path is extended, not duplicated.
- `.vscode/launch.json` is preserved.

## Tests
- `python -m py_compile optionedge_ai/data/live_snapshot_provider.py tests/remediation/test_phase1_static_live_snapshot_cache.py tests/remediation/test_phase0_guardrails_static.py` - PASS
- `python -m pytest tests/remediation -q` - 7 passed
