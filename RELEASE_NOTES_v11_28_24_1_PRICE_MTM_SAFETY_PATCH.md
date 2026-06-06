# OptionEdge_AI v11.28.24.1 — Price / MTM / Position Accounting Safety Patch

## Purpose
This patch hardens PAPER/LIVE position accounting before any LIVE use. It fixes misleading current-price and P&L displays for multi-leg option spreads, especially cases where dashboard showed `Current Price = 0` or average leg price instead of net spread value.

## P0 fixes
- Strategy-unit entry price for multi-leg spreads: net debit/credit, not average leg price.
- Strategy-unit quantity: spread quantity, not total leg quantity.
- Leg-wise current spread value: BUY legs minus SELL legs using valid LTP.
- Zero/missing option LTP is no longer treated as true zero price.
- Negative debit-spread current value is flagged as `CROSSED_OR_STALE_LTP` and `pnl_reliability=INVALID`.
- Position lifecycle risk no longer compares option premium with underlying stop-loss.
- Partial-exit premium gain uses entry/current spread values.
- CSV logger now expands schemas safely instead of silently dropping later MTM fields.

## P1 dashboard fixes
- Open positions now expose: `entry_spread_value`, `current_spread_value`, `spread_qty`, `leg_qty_total`, `price_status`, `pnl_reliability`, `mtm_warning`, `buy_leg_current`, `sell_leg_current`.
- Options/Greeks and position-control tables use spread-aware columns.
- Invalid MTM is shown as unreliable rather than a clean numerical P&L.

## P2 tests added
- Bull call spread entry calculation.
- Paper executor spread quantity and entry value.
- Missing/zero LTP safety.
- Negative debit-spread invalidation.
- Managed position MTM metadata and P&L calculation.

## Important note
Decision and risk gate behavior was not loosened. This patch improves accounting/display safety and does not force extra trades.
