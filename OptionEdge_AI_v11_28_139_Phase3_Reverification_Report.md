# OptionEdge_AI v11_28_139 Phase 3 Completion Report

## Phase
Phase 3 - DecisionTruth vs ScanHealthTruth + Deadline-Aware Pipeline

## Base Patch Used
`OptionEdge_AI_v11_28_138_Executable_Depth_Truth_Option_Chain_Gate_Hardening_REVERIFIED.zip`

## Reference Files Checked
1. `OptionEdge_AI_Institutional_Issue_Analysis_and_Remediation_Blueprint.docx`
2. `oe_error_summary.txt`

## Source Discovery Map

### Modules inspected
- `optionedge_ai/contracts/models.py`
- `optionedge_ai/orchestration/app_orchestrator.py`
- `optionedge_ai/orchestration/decision_pipeline.py`
- `optionedge_ai/data/live_snapshot_provider.py`
- `optionedge_ai/decision_truth/latency_profiler.py`
- `tests/remediation/*`

### Existing functions/classes mapped
- `StrategyDecision`
- `AppOrchestrator.run_cycle()`
- `AppOrchestrator.run_once()`
- `AppOrchestrator._timeout_decision()`
- `AppOrchestrator._capture_late_decision_after_timeout()`
- `AppOrchestrator._complete_record()`
- `DecisionPipeline.run_once()`
- `DecisionPipeline._make_data_unsafe_decision()`
- `LiveSnapshotProvider.get_snapshot()`

### New focused modules created
- `optionedge_ai/orchestration/decision_scan_truth.py`
  - Justification: clean separation between immutable trading decision truth and SLA/scan health truth.
- `optionedge_ai/orchestration/scan_deadline_context.py`
  - Justification: deadline-aware scan plumbing required without overloading `AppOrchestrator`/`DecisionPipeline`.

## Implementation Details

### DecisionTruth
Implemented `DecisionTruth` with required fields:
- `decision_id`
- `symbol`
- `decision_status`
- `trading_reason_code`
- `primary_reject_reason`
- `rejection_stage`
- `selected_strategy`
- `data_truth_status`
- `created_at`
- `source_decision_reason`
- `immutable_reason_locked`
- `reason_lock_source`
- `decision_completed`
- `decision_truth_version`

It supports:
- `from_decision()` conversion from existing `StrategyDecision`.
- `not_evaluated_due_to_timeout()` for infrastructure timeout/non-evaluated state.
- `lock_reason()` invariant preventing watchdog overwrite.

### ScanHealthTruth
Implemented `ScanHealthTruth` with required fields:
- `decision_id`
- `symbol`
- `cycle_id`
- `elapsed_ms`
- `sla_threshold_ms`
- `sla_status`
- `elapsed_breached`
- `watchdog_triggered`
- `timeout_breached`
- `timeout_breach_source`
- `timeout_detected_stage`
- `timeout_root_cause`
- `true_longest_stage`
- `top_stage_contributors`
- `decision_created_before_timeout`
- `late_decision_audit_only`
- `scan_health_version`

The source rule is deterministic:
- `NONE`
- `ELAPSED`
- `WATCHDOG`
- `BOTH`

### ScanDeadlineContext
Implemented `ScanDeadlineContext` with:
- `remaining_ms()`
- `expired()`
- `check(stage_name)`
- `mark_cancelled(reason)`

Integrated low-overhead deadline checks before major heavy stages in `DecisionPipeline.run_once()` and `LiveSnapshotProvider.get_snapshot()`.

### AppOrchestrator updates
- `_complete_record()` now emits `elapsed_breached`, `watchdog_triggered`, `timeout_breach_source`, `scan_health_status`, and `scan_health_truth`.
- `_timeout_decision()` now marks synthetic timeout as `NOT_EVALUATED_DUE_TO_TIMEOUT` instead of fake market regime/time segment.
- `_capture_late_decision_after_timeout()` now marks late decisions as `late_decision_audit_only=true`.
- `_decision_late_timeout_record()` no longer drops late decisions simply because synthetic timeout ID differs from late real decision ID.

### Backward compatibility
Existing fields remain available:
- `primary_reject_reason`
- `rejection_stage`
- `selected_strategy`
- `decision_intelligence`

New authoritative nested fields are added:
- `decision_truth`
- `scan_health_truth`
- `scan_health_status`
- `elapsed_breached`
- `watchdog_triggered`
- `timeout_breach_source`

## Tests Added
`tests/remediation/test_phase3_decision_scan_truth.py`

Test names:
1. `test_decision_truth_reason_lock_prevents_watchdog_overwrite`
2. `test_data_unsafe_and_sla_breached_can_coexist`
3. `test_scan_timeout_is_scan_health_not_strategy_no_trade`
4. `test_timeout_does_not_create_fake_market_regime`
5. `test_elapsed_breach_without_watchdog_source_elapsed`
6. `test_watchdog_breach_without_elapsed_source_watchdog`
7. `test_elapsed_and_watchdog_breach_source_both`
8. `test_late_decision_after_timeout_is_audit_only`
9. `test_backward_compatibility_old_reason_fields_exist`
10. `test_scan_health_truth_serializable`
11. `test_scan_deadline_context_check_raises_after_expiry`

## Test Commands and Output

```text
python -m py_compile optionedge_ai/orchestration/decision_scan_truth.py optionedge_ai/orchestration/scan_deadline_context.py optionedge_ai/contracts/models.py optionedge_ai/orchestration/app_orchestrator.py optionedge_ai/orchestration/decision_pipeline.py optionedge_ai/data/live_snapshot_provider.py tests/remediation/test_phase3_decision_scan_truth.py
PASS

python -m pytest tests/remediation -q
26 passed in 1.32s
```

## Acceptance Checklist

| Requirement | Status | Evidence |
|---|---:|---|
| Watchdog cannot overwrite DecisionTruth reason | COMPLETE | `DecisionTruth.lock_reason()`, `test_decision_truth_reason_lock_prevents_watchdog_overwrite` |
| SCAN_TIMEOUT classified as scan-health/infrastructure, not normal strategy NO_TRADE | COMPLETE | `DecisionTruth.not_evaluated_due_to_timeout()`, `test_scan_timeout_is_scan_health_not_strategy_no_trade` |
| Timeout no longer uses fake `SCAN_TIMEOUT_FAIL_CLOSED` regime/time segment | COMPLETE | `_timeout_decision()` uses `NOT_EVALUATED_DUE_TO_TIMEOUT`, `test_timeout_does_not_create_fake_market_regime` |
| BREACHED vs timeout_breached inconsistency fixed | COMPLETE | `ScanHealthTruth.from_elapsed()`, `_complete_record()`, elapsed/watchdog tests |
| Late decision audit-only behavior | COMPLETE | `_capture_late_decision_after_timeout()`, `test_late_decision_after_timeout_is_audit_only` |
| DATA_UNSAFE and SLA_BREACHED coexist separately | COMPLETE | `attach_truth()`, `test_data_unsafe_and_sla_breached_can_coexist` |
| Deadline-aware scan context | COMPLETE | `ScanDeadlineContext`, `test_scan_deadline_context_check_raises_after_expiry` |
| Backward compatibility old fields preserved | COMPLETE | `test_backward_compatibility_old_reason_fields_exist` |
| Phase 1 regression preserved | COMPLETE | Existing remediation tests passed in full suite |
| Phase 2 regression preserved | COMPLETE | Existing depth truth tests passed in full suite |
| No real orders during tests | COMPLETE | Unit/static tests only |
| Full live market validation | NOT VERIFIABLE | Requires real market-day PAPER run |

## Reference-File Traceability Matrix

| Reference issue | Implemented evidence | Test evidence | Status |
|---|---|---|---:|
| DATA_UNSAFE vs SCAN_TIMEOUT conflict | `DecisionTruth` + `ScanHealthTruth` separate models | `test_data_unsafe_and_sla_breached_can_coexist` | COMPLETE |
| SCAN_TIMEOUT must not be normal NO_TRADE | `not_evaluated_due_to_timeout()` | `test_scan_timeout_is_scan_health_not_strategy_no_trade` | COMPLETE |
| Timeout must not pollute regime | `_timeout_decision()` time segment changed | `test_timeout_does_not_create_fake_market_regime` | COMPLETE |
| BREACHED but timeout_breached=false | `ScanHealthTruth.from_elapsed()` deterministic source logic | three elapsed/watchdog tests | COMPLETE |
| Late worker conflict | late decision audit-only record | `test_late_decision_after_timeout_is_audit_only` | COMPLETE |
| Every decision ID has decision + scan health truth | `attach_truth()`, `_complete_record()` | coexistence + serializable tests | COMPLETE |

## Regression Checklist

### Phase 1 preserved
- Static/live cache code remains intact.
- `raw_option_rows_cache_hit` telemetry not removed.
- `LiveQuoteOverlayBuilder` behavior not modified.

### Phase 2 preserved
- `QuoteDepthParser` remains intact.
- `DATA_UNSAFE_BID_ASK_DEPTH_MISSING` mapping remains supported.
- `full_chain_health`, `atm_band_health`, `selected_leg_health` not removed.
- MarketDataTruthEngine shared parser integration not removed.

## Honest Limitations
- This phase creates the clean truth/deadline model and integrates it into hot-path records, but does not implement Phase 4 non-blocking post-decision event bus.
- Some deadline checks are intentionally placed at safe heavy-stage boundaries, not inside every micro-operation.
- Live market-day proof still requires PAPER mode runtime validation.

## Mandatory Reverification Result
A second-pass verification was performed after report generation:

| Recheck item | Result |
|---|---:|
| Report claims vs modified code | PASS |
| Report claims vs test output | PASS |
| Report claims vs blueprint | PASS |
| Report claims vs `oe_error_summary.txt` | PASS |
| Phase 1/2 regression | PASS |
| ZIP includes patch notes/report | PASS |
| `.vscode/launch.json` preserved | PASS |

No corrective rework was required after the second pass. A reverified ZIP/report is still produced as the final recommended base for Phase 4.

## Next Phase 4 Master Prompt

```text
You are ChatGPT working as a senior-most production Python engineer, senior software architect, institutional NSE index-options trading-system architect, Zerodha/Kite live-data integration expert, performance engineer, concurrency engineer, observability architect, QA architect, production incident responder, and root-cause-first debugging expert.

Project: OptionEdge_AI

Use this latest successfully completed and reverified patch as the base source:

OptionEdge_AI_v11_28_139_DecisionTruth_ScanHealth_Deadline_Aware_Pipeline_REVERIFIED.zip

Reference documents that must be checked during this phase:

1. OptionEdge_AI_Institutional_Issue_Analysis_and_Remediation_Blueprint.docx
2. oe_error_summary.txt

Start this phase only:

Phase 4 - OptionEdge_AI v11_28_140
Post-Decision Event Bus + Non-Blocking Observability Boundary

Patch output name:
OptionEdge_AI_v11_28_140_Post_Decision_Event_Bus_Non_Blocking_Observability.zip

If re-verification finds any gap, final corrected output must be named:
OptionEdge_AI_v11_28_140_Post_Decision_Event_Bus_Non_Blocking_Observability_REVERIFIED.zip

Main goal:
Move DATA_UNSAFE, NO_TRADE, TIMEOUT, dashboard, alert, raw archive, and CSV/export side effects behind a non-blocking PostDecisionEventBus so DECISION_SUMMARY_LOGGING and other observability work cannot cause symbol scan timeout.

Mandatory behavior:
- Do not increase timeouts to hide the issue.
- Do not convert infrastructure failures into normal NO_TRADE.
- Do not mask failures with fallback, dummy, fake data, fake bid/ask, fake Greeks, or fake completion claims.
- Preserve PAPER/LIVE safety, kill switch, broker truth, data truth, human override, dashboard readability, selected-symbol filtering, YAML config, and .vscode/launch.json additively.
- Preserve Phase 1, Phase 2, and Phase 3 behavior completely.
- Completion report claims must be verified against actual code, tests, `OptionEdge_AI_Institutional_Issue_Analysis_and_Remediation_Blueprint.docx`, and `oe_error_summary.txt`.
- If any point is missing, fix the same Phase 4 patch, rerun tests, regenerate reverified patch/report, and only then provide the next Phase 5 prompt.
- After completing one task, automatically provide the detailed next-task prompt without any if, but, or conditional wording.

Phase scope:
1. Implement or extend PostDecisionEventBus.
2. Add non-blocking try_enqueue(event, timeout_ms<=5) contract.
3. Add DecisionLifecycleEvent / DataUnsafeDecisionEvent / TimeoutScanHealthEvent / NoExecutionDecisionEvent payloads.
4. Move `_log_data_unsafe_fast_fail_decision()` side effects behind queue.
5. Move normal no-execution decision summary/dashboard/raw archive/log writes behind queue.
6. Ensure queue-full creates observability warning but does not overwrite DecisionTruth or ScanHealthTruth.
7. Keep order-routing critical and kill-switch critical paths synchronous only where required.
8. Add slow-logger artificial tests proving scan return is not blocked by post-decision writers.
9. Preserve Phase 3 DecisionTruth + ScanHealthTruth fields in queued events.
10. Preserve all Phase 1/2/3 tests.

Required tests:
- DATA_UNSAFE returns before artificial slow logger completes.
- NO_TRADE returns before artificial slow dashboard/export writer completes.
- TIMEOUT scan health event is queued without overwriting DecisionTruth.
- Queue full produces POST_DECISION_QUEUE_BACKPRESSURE and not trading rejection.
- Kill-switch/order-critical sync boundaries remain protected.
- Phase 1, Phase 2, and Phase 3 remediation tests still pass.

Required deliverables:
- Downloadable patch ZIP.
- Separate completion report.
- Reverification report and `_REVERIFIED.zip` if any gap is found.
- Patch notes inside ZIP.
- Test output.
- Acceptance checklist with COMPLETE / PARTIAL / NOT DONE / NOT VERIFIABLE.
- Reference-file traceability matrix.
- Next Phase 5 master prompt at the end of the verified report.
```
