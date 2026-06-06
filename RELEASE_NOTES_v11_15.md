# OptionEdge_AI v11.15 — Trade Book MTM Dashboard Fix

## Fixed
- Open Positions / Trade Book table now reads persistent position state from `data/positions/open_positions.json` instead of depending only on Live Chart payload.
- Symbol filter now applies to open positions and position lifecycle events.
- Current price, unrealized P&L, net P&L, SL, target, trailing stop and partial-exit state now come from position state when available.
- Position lifecycle events from `data/positions/position_events.jsonl` are surfaced in the dashboard timeline.
- Runtime position management now refreshes MTM using broker LTP for option legs when available and persists updated values back to position state.
- PAPER and LIVE both use the same MTM refresh path; LIVE safety/order gates are unchanged.
- Added optional broker `ltp()` read-only method for dashboard/position MTM.
- Dashboard shows `mtm_source` so the user can see whether data came from position state or fallback trade audit.

## Notes
- Current price/P&L can update only when option-leg LTP is available from broker quote or latest position state. If market data is unavailable, dashboard will display last known price instead of inventing a value.
- No order execution behavior was loosened in this patch.

## Validation
- Compile check passed.
- Pytest passed: 31 tests.
