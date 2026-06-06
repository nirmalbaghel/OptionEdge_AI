# OptionEdge_AI v11.28.28 - Institutional Proof & Execution Reliability Layer

This patch is built on top of v11.28.27 and focuses on institutional proof, broker execution recovery, and live reconciliation rather than adding new indicators.

## Added

### 1. Strategy Edge Proof Engine
- Adds `optionedge_ai/institutional_proof/strategy_edge_proof_engine.py`.
- Calculates strategy/instrument/regime evidence from closed trade logs:
  - sample size
  - expectancy in R
  - win rate
  - average R
  - average win/loss R
  - profit factor
  - max drawdown in R
  - MAE/MFE in R
  - slippage-adjusted P&L
  - expiry-day vs non-expiry-day expectancy
  - gap-up/gap-down expectancy
- LIVE/RESTRICTED mode fails closed when strategy evidence is insufficient or negative.
- PAPER/SHADOW can continue in forward-validation mode while clearly warning that edge is not yet statistically proven.

### 2. Pre-Trade Market Data Hard Gate
- Adds `optionedge_ai/institutional_proof/pre_trade_market_data_gate.py`.
- Blocks execution when option chain rows, fresh quotes, bid/ask, LTP, or spread sanity are missing/invalid.
- Designed especially for option buying/debit spreads where stale option quotes can create false P&L and bad same-day expiry entries.

### 3. Instrument Master Freshness Guard
- Adds `optionedge_ai/institutional_proof/instrument_master_freshness.py`.
- Auto-refreshes broker instrument master when stale.
- Blocks trading if the dynamic lot-size source is stale/unavailable and cannot be refreshed.
- Prevents trading on old symbol/lot-size metadata after exchange lot-size changes.

### 4. Institutional Broker Reconciliation Hard Gate
- Adds `optionedge_ai/institutional_proof/reconciliation_hard_gate.py`.
- Compares internal open position legs with broker positions/orders.
- Blocks/pauses trading on:
  - expected broker position missing
  - unexpected broker position
  - broker positions unreadable
  - broker orders unreadable
  - open broker orders present when configured as hard block

### 5. Execution Recovery Engine
- Adds `optionedge_ai/institutional_proof/execution_recovery_engine.py`.
- Retries failed/unconfirmed close legs under a strict retry budget.
- Does not silently book a fill without broker confirmation.
- Returns explicit `REPAIR_REQUIRED` / `EMERGENCY_REQUIRED` metadata when a partial/failure remains unresolved.

## Integrated

- `TradeDecisionIntelligenceLayer` now includes:
  - `strategy_edge_proof_engine`
  - `pre_trade_market_data_gate`
- `AppOrchestrator` now runs instrument-master freshness checks at startup and logs `instrument_master_freshness`.
- `AppOrchestrator` now logs `broker_reconciliation_hard_gate` and pauses trading on hard broker desync.
- `ExitOrderRouter` now invokes execution recovery for failed live exit legs.
- `ZerodhaLiveExecutor` now reports `ENTRY_REPAIR_REQUIRED` when a risky leg fails after hedge legs, avoiding fake-open status.
- Dashboard/Excel export includes the new logs in institutional sheets.

## Config

New config sections:

```yaml
institutional_proof:
  enabled: true
  min_strategy_sample: 30
  edge_lookback_trades: 200
  min_expectancy_r: 0.05
  min_win_rate: 0.42
  max_allowed_drawdown_r: 8.0
  live_requires_positive_edge: true
  paper_allows_unknown_edge: true

execution_recovery:
  enabled: true
  max_retries: 2
  retry_order_type: MARKET
  retry_price_slippage_pct: 0.75
  enable_emergency_squareoff: true
  fail_closed_on_unconfirmed: true

broker_reconciliation:
  block_on_unreadable: true
  block_on_open_orders: true

data_quality:
  require_fresh_option_quote_for_execution: true
  require_bid_ask_for_execution: true
  max_stale_option_rows_for_execution: 0
```

Broker settings also include:

```yaml
broker:
  auto_refresh_instruments_if_stale: true
  instrument_master_max_age_minutes: 1440
  block_trading_when_instrument_master_stale: true
```

## Validation

```text
120 passed, 1 warning
```
