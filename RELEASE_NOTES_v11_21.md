# OptionEdge_AI v11.21 — Unified Capital Safety Layer

## What changed

This patch adds an advanced-but-controlled capital safety foundation for both PAPER and LIVE execution.

## Core rule

`NO CAPITAL APPROVAL = NO TRADE`

## Added modules

`optionedge_ai/risk/capital/`

- `capital_config.py` — config-backed system capital limits
- `wallet_snapshot.py` — normalized wallet state for paper/live
- `wallet_provider_interface.py` — common wallet provider contract
- `paper_wallet_provider.py` — persistent paper wallet and capital accounting
- `broker_wallet_provider.py` — live broker wallet reader with config capital cap
- `wallet_provider_resolver.py` — mode-based provider selection
- `position_sizer.py` — capital-aware lots/quantity estimator
- `capital_rules.py` — all hard capital checks
- `capital_decision.py` — standardized approval/rejection output
- `capital_rejection.py` — reason codes and user-friendly messages
- `unified_capital_gate.py` — mandatory pre-order gate
- `capital_audit_logger.py` — JSONL audit trail
- `capital_event_publisher.py` — dashboard/log event adapter

## Execution integration

Before any order is sent to paper executor or live broker executor:

1. Unified capital gate evaluates the execution plan.
2. PAPER mode checks paper wallet.
3. LIVE mode checks broker wallet and uses `min(config capital, broker available cash)`.
4. Rejected trades are not silently ignored.
5. Capital rejection is logged into:
   - `capital_events`
   - `executions`
   - `trade_candidates`
   - `alerts`
   - dashboard tables

## Dashboard integration

A new `Capital Safety` dashboard page was added with:

- Configured capital
- Available capital
- Allowed capital per trade
- Capital rejection count
- Capital rejected trades table
- All capital gate events table

## Config added

`config/app_config.yaml`

```yaml
capital:
  enabled: true
  starting_capital: 50000
  enforce_in_paper: true
  enforce_in_live: true
  max_capital_per_trade_pct: 10
  max_risk_per_trade_pct: 1
  max_daily_loss_pct: 3
  max_open_trades: 2
  max_trades_per_day: 5
  capital_buffer_pct: 10
  min_capital_required_per_trade: 1000
  allow_margin_leverage: false
  short_option_margin_multiplier: 6
  live_fail_closed_on_broker_wallet_error: true
  paper_wallet_state_path: data/capital/paper_wallet.json
  capital_events_path: data/logs/capital_events
```

## Validation

- Python compile check passed for the full `optionedge_ai` package.
- Dashboard payload smoke test passed.
- Unified capital gate smoke test passed and generated expected approval for one affordable NIFTY paper lot.
