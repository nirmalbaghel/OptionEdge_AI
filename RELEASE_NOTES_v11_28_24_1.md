# OptionEdge_AI v11.28.24.1 — Price, MTM, Capital Wallet and Sidebar Safety Patch

## P0 safety fixes
- Multi-leg spread entry value uses net debit/credit, not average leg price.
- Spread quantity is separated from total leg quantity.
- Missing/zero option LTP is not treated as a valid zero current price.
- Negative debit-spread current value is marked as crossed/stale instead of displayed as reliable MTM.
- Paper wallet blocks capital from persisted open positions and does not reset available capital to configured capital on the next day while positions remain open.
- Defined-risk debit spreads block net debit; credit verticals block max-loss proxy; naked/complex short structures retain conservative short-option margin proxy.
- Dashboard KPI available capital uses effective capital after open position blocks and open P&L, not blind configured capital.

## P1 dashboard improvements
- Open positions expose entry spread, current spread, spread qty, leg qty total, blocked capital, price status and PnL reliability.
- Capital cards include Available Capital, Blocked Capital and Used Capital.
- Collapsed sidebar uses a professional icon-only rail with tooltip and flyout menu.

## P2 tests
- Added tests for defined-risk spread capital blocking, paper wallet effective capital, and collapsed sidebar icon rail/flyout markup.
- Targeted tests pass.

## Remaining baseline failures
These existed outside this patch scope and still need separate cleanup before LIVE:
- Default Kite config warning expectation.
- Legacy dashboard section ID tests.
- Legacy live chart cockpit ID tests.
- Greeks surface quality score baseline.
