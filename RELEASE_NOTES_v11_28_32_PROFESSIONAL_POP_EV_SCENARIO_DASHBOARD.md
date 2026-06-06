# OptionEdge_AI v11.28.32 — Professional POP / EV Scenario Engine + Dashboard Table Framework

## Scope
Built on v11.28.31 without replacing the existing trading flow. This patch adds the institutional Phase 3 quant gate and dashboard-wide professional table readability fixes.

## Core Quant Upgrade
- Added `optionedge_ai/quant/` package:
  - `option_distribution_model.py`
  - `monte_carlo_scenario_engine.py`
  - `skew_adjusted_pop_engine.py`
  - `expected_value_engine.py`
  - `tail_risk_engine.py`
  - `scenario_payoff_matrix.py`
  - `transaction_cost_model.py`
  - `professional_scenario_engine.py`
- RiskRewardCalculator now uses professional scenario output instead of simple uniform payoff-grid POP.
- Added calculations:
  - distribution-weighted Probability of Profit
  - Expected Value
  - Expected R
  - probability of max loss
  - probability of 50% loss
  - probability of target hit
  - probability of stop hit
  - p5 / p50 / p95 payoff
  - slippage-adjusted EV
  - bid/ask-cost-adjusted EV
  - theta-decay-adjusted EV
  - IV-crush-adjusted EV
  - same-day theta dominance flag

## Trading Behavior
- Same POP/EV/scenario logic is used for PAPER and LIVE through the shared decision pipeline.
- No fake/dummy market data is introduced in the pipeline; volatility context is taken from the live volatility layer/chain context.
- Fail-closed rules reject trades when:
  - EV is not positive after costs
  - POP is below threshold
  - expected R is weak
  - cost-adjusted RR fails
  - tail risk is too high
  - probability of max loss / 50% loss is too high
  - same-day theta decay dominates expected move
  - IV-crush adjusted EV is not positive for debit structures

## Dashboard Upgrades
- Added grouped pages under **System, Safety & Reports**:
  - Data Truth Gate
  - Professional POP / EV Scenario Engine
- Added Data Truth visible dashboard section with:
  - Summary cards
  - Data Truth checks table
  - Per-leg Data Truth table
  - selected-symbol filtering
  - empty states
- Added POP/EV Scenario dashboard with:
  - summary cards
  - decision records table
  - scenario payoff matrix
- Added global professional table framework:
  - no broken headers
  - `white-space: nowrap` headers and cells
  - horizontal scroll
  - sticky headers
  - numeric right alignment
  - status badges
  - long-value truncation with tooltip
  - trade/order/decision ID truncation with tooltip
  - leg summary controlled wrapping
  - dashboard-wide behavior via one renderer, not table-by-table patching

## Excel / Reports
- Added sheets:
  - Quant Scenario EV
  - Scenario Payoff Matrix
- Data Truth and Volatility sheets remain synchronized with dashboard pages.

## Validation
- Targeted tests: `tests/test_v11_28_32_professional_pop_ev_scenario_dashboard.py`
- Full regression: `138 passed, 1 warning`
- Hard dry run:
  - Python compileall passed
  - dashboard HTML contains Data Truth Gate and Quant Scenario pages
  - global professional table framework present
