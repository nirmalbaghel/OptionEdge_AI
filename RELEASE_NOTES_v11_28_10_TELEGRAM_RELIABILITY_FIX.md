# OptionEdge_AI v11.28.10 - Telegram Reliability Fix

## Fixed
- Telegram now supports both config styles:
  - `notifications.telegram`
  - simple top-level `telegram`
- If nested Telegram config still contains placeholders but top-level config contains real credentials, the top-level credentials are used automatically.
- Telegram default channel severity now follows `notifications.global_min_severity` instead of silently requiring only ERROR alerts.
- Added `--test-telegram` command for direct diagnostics.
- Added notifier diagnostics showing whether token/chat_id were detected, which config source was used, current min severity, and last delivery result.

## Recommended command
```bash
python -m optionedge_ai.main --config config/app_config.yaml --test-telegram
```

## Recommended config
```yaml
telegram:
  enabled: true
  bot_token: "YOUR_REAL_BOT_TOKEN"
  chat_id: "YOUR_REAL_CHAT_ID"
  min_severity: WARNING
```

Or use:

```yaml
notifications:
  telegram:
    enabled: true
    bot_token: "YOUR_REAL_BOT_TOKEN"
    chat_id: "YOUR_REAL_CHAT_ID"
    min_severity: WARNING
```
