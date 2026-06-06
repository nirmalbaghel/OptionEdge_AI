# OptionEdge_AI v11.28.12 - Telegram YES/NO Trade Confirmation Gate

Adds configurable Telegram approval before PAPER/LIVE execution.

## New config

```yaml
trade_confirmation:
  enabled: false
  apply_modes: [PAPER, LIVE]
  timeout_seconds: 90
  poll_interval_seconds: 2
  default_action_on_timeout: REJECT
  fail_open_when_telegram_unavailable: false
  enable_inline_buttons: true
  allow_text_reply: true
  require_decision_id_in_text_reply: true
```

## Behavior

- When disabled, approved trades execute directly as before.
- When enabled, after all risk/capital/duplicate gates pass, OptionEdge_AI sends a Telegram approval request.
- Execution happens only after YES.
- NO or timeout blocks execution.
- Applies to both PAPER and LIVE by default.

