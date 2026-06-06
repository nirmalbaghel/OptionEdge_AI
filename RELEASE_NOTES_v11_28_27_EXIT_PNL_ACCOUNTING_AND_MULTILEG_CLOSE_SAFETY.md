# OptionEdge_AI v11_28_27 - Exit P&L Accounting and Multi-leg Close Safety

This patch is built on top of `v11_28_26_dynamic_lot_size_safety` and closes the remaining calculation/execution safety gaps found in the post-audit.

## Critical fixes

1. **Multi-leg exit now closes every leg**
   - `ExitOrderRouter` treats `action.exit_quantity` as strategy-unit quantity per leg.
   - A 1-lot 2-leg BANKNIFTY spread now sends close quantity on both legs.
   - The old shared-remaining-bucket behavior is removed.

2. **Paper exit P&L uses current spread value**
   - Paper exits no longer pass `entry_price` as the exit price.
   - Realized P&L is now calculated from the latest `current_spread_value`.

3. **Partial/full exit synchronizes leg open quantities**
   - `PositionLifecycleTracker.apply_exit_fill()` now reduces `leg.open_quantity` along with `position.open_quantity`.
   - This prevents stale exposure, incorrect MTM, wrong dashboard risk, and wrong capital blocking after partial exits.

4. **Live exit requires broker fill confirmation**
   - LIVE exit router now waits for broker order confirmation where polling is available.
   - Statuses are explicit: `LIVE_EXIT_FILLED_CONFIRMED`, `LIVE_EXIT_PARTIAL`, `LIVE_EXIT_REJECTED`.
   - `LIVE_EXIT_SENT` is no longer treated as booked/closed success.

5. **Dynamic lot-size fail-closed at decision stage**
   - Decision pipeline now rejects with `BROKER_LOT_SIZE_UNAVAILABLE` when broker-resolved lot size is unavailable in production/PAPER/LIVE path.
   - Static/default lot-size fallback is allowed only when `execution.allow_offline_lot_size_fallback=true` and mode is SHADOW/RESEARCH/BACKTEST/DEMO.

6. **Mandatory SL protection**
   - Target-only protection no longer marks active positions safe.
   - Default rule requires mandatory verified stop-loss; optional config can require SL + target.

## Tests

Full regression result:

```text
115 passed, 1 warning
```

New targeted test file:

```text
tests/test_v11_28_27_exit_pnl_accounting_and_multileg_close_safety.py
```

## Files changed

```text
optionedge_ai/position_management/exit_order_router.py
optionedge_ai/position_management/position_lifecycle_tracker.py
optionedge_ai/orchestration/app_orchestrator.py
optionedge_ai/orchestration/decision_pipeline.py
optionedge_ai/institutional_live_safety/order_lifecycle_state_machine.py
tests/test_v11_28_27_exit_pnl_accounting_and_multileg_close_safety.py
```
