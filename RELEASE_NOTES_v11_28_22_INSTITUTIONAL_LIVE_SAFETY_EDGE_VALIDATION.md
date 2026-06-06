# OptionEdge_AI v11.28.22 — Institutional Live Safety & Edge Validation Layer

This patch matures the system from feature-rich to evidence-driven and live-safety aware.

## Added

- Strategy Edge Score Engine
- Symbol-wise Strategy Performance Matrix
- Time-window and regime-aware edge notes
- Pre-Trade Data Quality Gate
- Symbol-wise data health score
- Option premium freshness, OI freshness, websocket stability and spread quality checks
- Broker Reconciliation v2
- Internal vs broker position diff detection
- Orphan order detection
- Forced broker sync dashboard status
- Realistic Option Fill Simulator
- Bid/ask spread realism
- Liquidity-aware fill checks
- Spread shock and estimated charges
- Loss Prevention Intelligence
- Bad-day detector
- Overtrading guard
- Premium trap detector
- Late-entry warning
- Confidence-vs-risk conflict detector
- Telegram Advanced Approval Preview
- YES / NO / PAPER_ONLY / REDUCE_QTY / DETAILS action model
- Signal TTL and revalidation awareness
- Dashboard Context Controller v2
- No-Trade Intelligence
- Multi-symbol opportunity ranking
- Event/expiry risk summary
- Capital growth planner
- Trade journal intelligence
- Portfolio heat and exposure status
- Kill-switch command center state
- Post-session learning review with human approval requirement

## Dashboard

New page: **Institutional Live Safety & Edge Validation**

The page is symbol-scoped and compact. Raw diagnostic detail is kept inside professional grids; summary cards remain readable for non-technical review.

## Safety

This patch does not bypass existing execution rules, risk gates, Telegram confirmation, broker reconciliation, or small-capital protections. It adds additional measurement and blocking context.

## Configuration

New config block: `institutional_live_safety` in `config/app_config.yaml`.

## Validation

- Python compile
- Unit tests for edge scoring, data quality gate, broker reconciliation, loss prevention and dashboard payload
- Dashboard JavaScript syntax check
