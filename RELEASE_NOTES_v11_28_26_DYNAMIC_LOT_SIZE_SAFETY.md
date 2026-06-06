# OptionEdge_AI v11.28.26 - Dynamic Lot Size & Quantity Safety Hardening

## Why this patch exists
This patch closes the unsafe quantity path where BANKNIFTY/NIFTY option trades could be displayed or routed with arbitrary quantities such as 65, 100, or stale config-based lot sizes. Exchange-traded options must execute only in valid lot-size multiples. The system must not rely on static config lot sizes when broker instrument master data is available.

## Implemented

### 1. Dynamic lot-size source of truth
- Added dynamic lot-size resolution from `data/instruments/kite_instruments.csv` through `KiteInstrumentMaster.resolve_lot_size()`.
- The decision pipeline now prefers broker instrument master lot sizes before falling back to deprecated config values.
- Exact tradingsymbol resolution attaches broker metadata to every `OptionLeg`: `tradingsymbol`, `instrument_token`, and `lot_size`.

### 2. Fail-closed lot quantity guard
- Added `optionedge_ai/execution/lot_size_guard.py`.
- Validates every execution plan before capital approval, paper fill, live order building, and live executor validation.
- Blocks if:
  - tradingsymbol is unresolved,
  - lot_size is missing,
  - quantity is not a positive multiple of resolved lot size,
  - multi-leg spread legs use mixed lot sizes,
  - spread legs have unequal lot counts.

### 3. Paper and live both protected
- `AppOrchestrator` now resolves symbols and dynamic lot sizes before supervisor/capital/execution gates.
- `UnifiedCapitalGate` rejects invalid lot quantities before capital sizing.
- `OrderPlanBuilder` refuses invalid broker orders.
- `PaperExecutor` refuses invalid virtual fills, so paper mode cannot hide quantity bugs.
- `ZerodhaLiveExecutor` performs one final fail-closed lot validation before live order placement.

### 4. Capital and position sizing corrected
- `PositionSizer` no longer guesses lot size from arbitrary quantity.
- Invalid quantity like BANKNIFTY `100` with lot size `30` is rejected instead of rounded silently.
- Capital resizing uses approved lots × broker lot size.

### 5. Dashboard/report clarity
- Added log categories:
  - `symbol_resolution`
  - `lot_size_validation`
- Dashboard and Excel report now include lot validation records.
- Quantity labels distinguish:
  - `approved_lots`
  - `lot_size`
  - `executable_quantity`
  - `total_leg_quantity` as diagnostic only.

## Important behavior
- The system does not trade arbitrary quantities.
- For a 2-leg spread with 1 lot and lot size 30:
  - executable quantity per leg = 30
  - total leg quantity diagnostic = 60
  - this does not mean 60 lots.
- If lot size changes in the future, refreshing the broker instrument master updates the source of truth automatically.

## Validation
`pytest -q` result:

```text
110 passed, 1 warning
```
