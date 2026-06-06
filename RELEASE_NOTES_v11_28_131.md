# OptionEdge_AI v11_28_131 — Market-Hour Runtime Validation & Hot-Path Evidence Closure

## Purpose
This patch validates and hardens v11_28_130 runtime evidence plumbing. It does not claim user-machine live-market success without a fresh v11_28_130/v11_28_131 market-hour log.

## Changes
- Added cycle-aware decision pipeline stage events.
- Added timeout in-progress stage timing so timeout diagnostics cannot lose the active stage elapsed time.
- Merged snapshot and decision-pipeline timings in symbol completion records so successful scans expose both data-fetch and decision hot-path timings.
- Added runtime console-log evidence validator for market-hour logs.
- Added v11_28_131 tests for stage trace validation, timeout semantics, runtime evidence parsing, and remaining hot-path closure.

## Validation
- compileall passed.
- Focused v101-v107 + patch77/80 + v130 + v131 regression/load suite passed: 82 tests.
- CLI help passed.
- Safe dry-run on this sandbox stopped before runtime because local config lacks Kite credentials; this is expected and safe.

## Live-market limitation
Real user-machine market-hour validation remains required using a valid Kite token.
