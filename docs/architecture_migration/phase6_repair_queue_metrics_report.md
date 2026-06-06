# Phase 6 Repair Queue Metrics Report

Verified metrics include queue lag, queue depth by priority, dedupe counts, circuit states, retry budget exhaustion, rate limit blocks, micro-batch flush count, output write count, and no-wait current-decision metrics.

Critical invariants:
- `current_decision_waited_for_repair = false`
- `scan_time_repair_wait_ms = 0.0`
- `repair_current_decision_wait_ms = 0.0`
