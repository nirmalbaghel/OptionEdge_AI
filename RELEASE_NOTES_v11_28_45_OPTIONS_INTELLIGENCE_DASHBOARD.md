# OptionEdge_AI v11.28.45 — Options Intelligence Dashboard

## Scope
Adds a production-style Options Intelligence dashboard phase on top of v11.28.44 without breaking the existing PAPER/LIVE execution flow.

## Added
- New grouped sidebar section: **Options Intelligence**
  - Option Chain Pro
  - OI/Greeks Market Mood
  - Strike Insights Panel
- Dynamic options intelligence builder:
  - Uses live/pipeline data only from existing logs: strike selection legs, trade legs, data-truth legs, volatility intelligence, prediction records and decision records.
  - Does not inject dummy strikes, fake OI, fake Greeks or hardcoded market values.
  - Missing data remains blank/WAITING so the dashboard clearly shows data availability.
- Option Chain Pro UI:
  - OI / Greeks toggle
  - CALLS / STRIKE / PUTS professional layout
  - ATM strike highlighting
  - OI pressure bars when OI/OI-change data is available
  - Summary cards: PCR, Max Pain, ATM IV, Theta Risk
- Market Mood AI panel:
  - Market Mood
  - Direction Bias
  - OI Interpretation
  - Greeks Interpretation
  - Support / Resistance
  - Premium Risk
  - Expiry Risk
  - Suggested Strategy
  - Action
  - Simple Explanation
- Strike Insights Panel:
  - Selected ATM/strike overview
  - Call/Put LTP, OI, IV, Delta, Theta, Vega, Gamma
  - Max pain relation
  - Simple interpretation and risk snapshot
- Excel export sheets:
  - Option Chain Pro
  - Option Greeks Heat
  - Option Market Mood AI
  - Option Strike Insights

## Decision-making stance
This patch keeps OI/Greeks intelligence as `OBSERVE_ONLY_PENDING_VALIDATION` so it can be reviewed in live market behavior before being promoted into a hard decision gate. It is visible in both PAPER and LIVE dashboards and does not bypass existing risk, governance, execution, broker-truth, or human approval controls.

## Verification
- Python compile smoke test passed for new modules and modified dashboard files.
- Dashboard payload smoke test passed for BANKNIFTY on 2026-05-26 logs.
- Excel export generation smoke test passed.
- Regression subset passed:
  - `tests/test_v11_28_45_options_intelligence_dashboard.py`
  - `tests/test_v11_28_44_execution_siren_alerts.py`
