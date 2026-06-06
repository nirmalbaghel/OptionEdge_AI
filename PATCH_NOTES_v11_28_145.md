# OptionEdge_AI v11_28_145 Patch Notes

## Event Context Exception Truth + Console Output Hardening

- Fixed missing `time` import in `decision_pipeline.py` for event_context/professional_context timing.
- Added explicit pipeline-stage-exception decision path so code exceptions are not mislabeled as SCAN_TIMEOUT.
- Hardened `DecisionLatencyProfiler` so failed stages do not complete as OK.
- Added cycle SLA aggregation using child symbol SLOW/BREACHED/EXCEPTION health.
- Added display-safe console/report fields for selected strategy and NOT_EVALUATED capital.
- Preserved v11_28_144 executable-depth before IV/Greeks hardening.
- Added remediation tests for event_context exception truth, stage lifecycle, cycle SLA, and console output normalization.

## Test Result

`python -m pytest tests/remediation -q` → `119 passed`.

## Validation Status

Fresh PAPER market-day validation is still required. LIVE readiness is not proven.
