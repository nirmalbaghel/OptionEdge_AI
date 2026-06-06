# Runtime Evidence Validation Report

Source: `/mnt/data/console_2026-06-02(2).log`
Parsed events: `35`
Overall status: **FAIL**

| Check | Status | Evidence | Detail |
|---|---:|---:|---|
| dashboard_background_started | PASS | 1 | Dashboard should run in background mode for scan+dashboard profile. |
| continuous_started | PASS | 1 | Continuous scanner must start after dashboard background launch. |
| cycle_started | PASS | 2 | At least one market scan cycle should start. |
| parallel_symbol_scan_started | PASS | 2 | NIFTY/BANKNIFTY parallel scan should start. |
| live_quote_completed | PASS | 8 | Kite index/option quote stages should complete when token/data are healthy. |
| decision_pipeline_stage_trace | FAIL | 0 | Decision pipeline should emit sub-stage STARTED and COMPLETED records. |
| symbol_completion_timings | FAIL | 4 | NIFTY: empty stage_timings_ms; NIFTY: broad timeout stage DECISION_PIPELINE_RUN_ONCE; BANKNIFTY: empty stage_timings_ms; BANKNIFTY: broad timeout stage DECISION_PIPELINE_RUN_ONCE; NIFTY: empty stage_timings_ms; NIFTY: broad timeout stage DECISION_PIPELINE_RUN_ONCE; BANKNIFTY: empty stage_timings_ms; BANKNIFTY: broad timeout stage DECISION_PIPELINE_RUN_ONCE |
| timeout_semantics | FAIL | 4 | timeout diagnostic empty stage_timings_ms: NIFTY; timeout diagnostic broad active_stage: NIFTY; timeout diagnostic missing BLOCK action: NIFTY; timeout diagnostic empty stage_timings_ms: BANKNIFTY; timeout diagnostic broad active_stage: BANKNIFTY; timeout diagnostic missing BLOCK action: BANKNIFTY; timeout diagnostic empty stage_timings_ms: NIFTY; timeout diagnostic broad active_stage: NIFTY; timeout diagnostic missing BLOCK action: NIFTY; timeout diagnostic empty stage_timings_ms: BANKNIFTY; timeout diagnostic broad active_stage: BANKNIFTY; timeout diagnostic missing BLOCK action: BANKNIFTY |
| kite_auth_errors_absent | PASS | 0 | No Kite TokenException/Incorrect api_key evidence should appear. |
