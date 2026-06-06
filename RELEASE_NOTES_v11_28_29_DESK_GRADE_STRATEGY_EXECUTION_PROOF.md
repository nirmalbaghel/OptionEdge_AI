# OptionEdge_AI v11.28.29 — Desk-Grade Strategy & Execution Proof Layer

This patch upgrades the weak areas identified in the v28 institutional audit. It does not add random indicators. It hardens proof, execution, reconciliation, microstructure, strategy implementation depth, and operational-readiness evidence.

## Major upgrades

### 1. Setup-level Strategy Edge Proof
- Added setup-level validation instead of only strategy-name averages.
- Added regime-level minimum sample gate.
- Added walk-forward validation.
- Added out-of-sample expectancy.
- Added bootstrap positive-edge probability.
- Added confidence interval for expectancy.
- Added context-slice diagnostics: expiry day, same-day expiry, gap type, regime, setup key.
- LIVE/RESTRICTED mode fails closed when edge evidence is insufficient.

### 2. Real strategy-specific complex structures
Complex strategy names are no longer silently mapped to a simple debit spread.
- `ratio_spread`: true 1x2 structure.
- `backspread`: true 1x2 convex structure.
- `synthetic_future_arbitrage`: call-buy + put-sell parity structure.
- `expiry_pinning`: narrow iron-fly/pin structure.
- `vrp_harvesting`: defined-risk iron-condor short-vol structure.
- `calendar_spread`: explicit near/far expiry structure with live metadata requirement.

### 3. Professional RR / POP model
- Replaced uniform-grid POP with IV-implied distribution-weighted POP.
- Added lognormal terminal scenario weighting.
- Added time-to-expiry and volatility inputs.
- Added skew adjustment.
- Added tail-risk checks using weighted 5th/95th percentile payoff.
- RR approval now considers net expected value after costs and slippage.

### 4. Desk-grade market microstructure gate
Pre-trade execution can now block on:
- stale selected-leg quote timestamp,
- wide bid/ask spread percentage,
- insufficient bid/ask depth for intended quantity,
- estimated impact cost,
- low last-traded quantity,
- broker quote vs websocket quote mismatch,
- adverse orderbook imbalance.

### 5. Quantity-level broker reconciliation
Broker reconciliation now compares:
- symbol,
- signed quantity,
- exchange,
- product,
- average price tolerance,
- broker P&L vs internal P&L tolerance,
- open orders,
- partial orders,
- rejected OptionEdge_AI orders,
- unexpected broker positions.

Broker unreadability is no longer hidden as an empty position list in the Zerodha adapter.

### 6. Execution repair and emergency handling
Execution recovery now:
- cancels stale open orders before retry,
- retries exact failed-leg quantity,
- escalates limit-to-market style retry policy,
- detects potential naked/unhedged exposure,
- requires manual/broker square-off if retry budget fails,
- keeps trading paused when a leg remains unresolved.

### 7. Operational Proof Engine
New evidence layer summarizes:
- shadow-run days,
- paper-vs-broker P&L delta,
- slippage average and p95,
- missed trades,
- broker desync events,
- stale quote blocks,
- strategy-wise edge summaries,
- regime-wise P&L,
- same-day expiry P&L.

## New/changed files
- `optionedge_ai/institutional_proof/strategy_edge_proof_engine.py`
- `optionedge_ai/institutional_proof/pre_trade_market_data_gate.py`
- `optionedge_ai/institutional_proof/reconciliation_hard_gate.py`
- `optionedge_ai/institutional_proof/execution_recovery_engine.py`
- `optionedge_ai/institutional_proof/operational_proof_engine.py`
- `optionedge_ai/risk_reward/rr_calculator.py`
- `optionedge_ai/strike_selection/final_strike_engine.py`
- `optionedge_ai/broker/zerodha_kite_client.py`
- `config/app_config.yaml`
- `tests/test_v11_28_29_desk_grade_strategy_execution_proof.py`

## Validation

```text
127 passed, 1 warning
```

## Important safety note
This patch raises the system toward desk-grade architecture. Real-money readiness still requires live forward evidence. The new Operational Proof Engine is designed to prove that evidence before scaling.
