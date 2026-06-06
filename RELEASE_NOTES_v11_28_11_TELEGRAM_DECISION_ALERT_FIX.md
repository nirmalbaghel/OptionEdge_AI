# OptionEdge_AI v11.28.11 - Telegram Decision Alert Routing Fix

This patch fixes the case where Telegram credentials are valid and external test pages can send messages, but OptionEdge_AI itself does not send trade/no-trade alerts.

## Root cause
Previous versions could log normal decision outcomes to CSV/dashboard without routing them through `AlertManager -> NotificationRouter -> TelegramNotifier`. Chart intelligence alerts had a route, but ordinary `NO_EXECUTION`, rejected trade decisions, and paper execution updates were not consistently emitted as Telegram notifications.

## Fixes
- Sends a startup route-verification alert through the real production alert path.
- Sends Telegram alerts for no-trade/rejected decisions.
- Sends Telegram alerts for paper/live execution updates.
- Adds notification diagnostics rows into logs.
- Keeps duplicate no-trade spam under control by suppressing repeated identical messages for 60 seconds.

## Config switches
```yaml
notifications:
  telegram:
    enabled: true
    bot_token: "YOUR_REAL_BOT_TOKEN"
    chat_id: "YOUR_REAL_CHAT_ID"
    min_severity: WARNING
    send_startup_alert: true
    send_decision_alerts: true
    send_no_trade_alerts: true
    send_trade_execution_alerts: true
  rate_limits:
    suppress_duplicate_seconds: 60
```

## Test
```bash
python -m optionedge_ai.main --config config/app_config.yaml --test-telegram
python -m optionedge_ai.main --config config/app_config.yaml --once
```

The `--once` command should now send a startup route alert and, if no trade is taken, a no-trade reason alert.
