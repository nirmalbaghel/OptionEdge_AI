# Phase 6 Forbidden Runtime REST/Repair Audit

Generated: 2026-06-06 13:58:44

Scope: optionedge_ai/orchestration, optionedge_ai/runtime, optionedge_ai/state_store.

Decision hot-path direct repair wait checks passed for DecisionPipeline.run_once and SnapshotReadService.read.

| Pattern | File | Line | Classification | Text |
|---|---|---:|---|---|
| `.ltp(` | `optionedge_ai/orchestration/app_orchestrator.py` | 3032 | REVIEWED_NOT_DECISION_HOT_PATH | `prices = self.broker.ltp(symbols) or {}` |
| `time.sleep(` | `optionedge_ai/orchestration/post_decision_event_bus.py` | 251 | POST_DECISION_OR_BACKGROUND | `time.sleep(0.01)` |
| `time.sleep(` | `optionedge_ai/orchestration/post_decision_event_bus.py` | 479 | POST_DECISION_OR_BACKGROUND | `time.sleep(0.01)` |