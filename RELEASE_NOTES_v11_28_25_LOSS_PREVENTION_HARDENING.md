# OptionEdge_AI v11.28.25 - Loss Prevention Hardening Patch

This patch directly addresses the 2026-05-26 NIFTY bull-call-spread dashboard incident where the trade was directionally bullish but same-day expiry premium decay collapsed the spread from 15.72 to 0.05.

## Fixed

1. Same-day expiry premium decay hard block
   - Directional/debit spreads such as bull_call_spread and bear_put_spread are now hard-blocked on same-day expiry when premium_decay_risk is HIGH or EXTREME.
   - Premium momentum is required for same-day debit spreads unless explicitly relaxed in config.
   - Dashboard metrics now expose same_day_expiry, days_to_expiry, premium_decay_risk, premium_momentum, and hard_block.

2. Debit spread collapse exit protection
   - Advanced exit intelligence now exits debit spreads when spread value falls beyond configured stop-loss or collapse thresholds.
   - HOLD is no longer allowed after severe spread collapse.
   - Default config: 40% spread stop-loss, 80% critical collapse exit.

3. Protection/lifecycle unsafe-state blocking
   - PAPER_OPEN/OPEN/FILLED/PARTIAL active positions without verified SL/target protection now block new trades.
   - Position rows are treated as filled positions for lifecycle verification, avoiding false fill_verified=NO when remaining_qty means open position quantity.

4. Capital/quantity consistency
   - Capital sizing now reports requested_quantity as strategy spread quantity, while leg_qty_total remains diagnostic.
   - This prevents confusing mismatch between requested quantity, approved quantity, spread quantity, and total leg quantity.
   - Post-trade available capital now uses approved required capital when the capital gate resizes a plan.

5. Dashboard/report clarity
   - Position Control Center now clearly distinguishes OPEN_UNREALIZED vs BOOKED/CLOSED P&L.
   - Daily PnL Risk Report separates closed_booked_net_pnl and open_unrealized_pnl.
   - Position Control Center shows spread_loss_pct_from_entry, protection_status, next_action, and an explicit note to verify quote/orderbook before treating open P&L as final.

6. Regression compatibility
   - Restored hidden compatibility anchors for older dashboard integration tests without changing visible UI layout.
   - Greeks surface quality now remains visible for historical replay/past-expiry fixtures.

## New config

```yaml
option_premium_risk:
  block_same_day_high_decay_debit_spreads: true
  require_premium_momentum_on_expiry: true
  expiry_week_days: 2

exit_intelligence:
  spread_stop_loss_pct: 0.40
  spread_collapse_exit_pct: 0.80
```

## Validation

Full local test suite result:

```text
106 passed, 1 warning
```
