# OptionEdge_AI v11.28.68 — Dashboard UAT Readability & Selected Index Ticker Patch

## Purpose
This patch focuses on dashboard UAT feedback without changing trading logic, configuration, broker flow, or existing execution gates.

## Implemented
- Added selected-symbol aware index ticker strip in the dashboard header.
  - NIFTY view shows NIFTY 50 + SENSEX when live index truth is available.
  - BANKNIFTY view shows BANKNIFTY + NIFTY 50 + SENSEX when available.
  - ALL view shows NIFTY 50 + BANKNIFTY + SENSEX when available.
  - No dummy/fake index values are inserted; missing data is shown as waiting for live index truth.
- Improved high-column dashboard readability.
  - High-column records now render as vertical UAT cards first.
  - Raw wide grid remains available under Advanced raw table.
  - This reduces unnecessary horizontal scrolling for Unified Truth, audit, lifecycle, violation and other high-column pages.
- Added compact dashboard spacing polish.
- Added guarded page rendering for major dashboard sections so one page render issue does not break unrelated pages.

## Preserved
- Existing trading flow unchanged.
- PAPER/LIVE behavior unchanged.
- Existing dashboard global look-and-feel preserved.
- Option Chain Pro scoped CSS isolation preserved.
- No config changes.
- No fake/dummy data.
- No decision/execution gate bypass.

## Validation
- Python compile check passed.
- Dashboard JavaScript syntax check passed.
