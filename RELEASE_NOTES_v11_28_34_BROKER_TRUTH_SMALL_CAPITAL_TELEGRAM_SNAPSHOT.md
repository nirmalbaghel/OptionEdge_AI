# OptionEdge_AI v11.28.34 — Broker Truth 2.0 + Small Capital Intelligence + Telegram Chart Snapshots

## Purpose
This patch builds the next institutional reliability layer on top of v11.28.33 without replacing the existing trading flow.

Current flow remains intact:

`scan → MTF → strategy suitability → risk → data truth → volatility → POP/EV → smart execution → capital → execution → exit`

Added layers:

- Broker Truth & Reconciliation 2.0
- Small Capital Capital-Efficiency Intelligence
- Telegram Chart Snapshot Intelligence

## Broker Truth & Reconciliation 2.0
New package: `optionedge_ai/broker_truth/`

Adds quantity-level reconciliation across:

- exchange
- product
- tradingsymbol
- signed quantity
- average price
- P&L
- open orders
- partial/rejected orders

LIVE/RESTRICTED behavior is fail-closed when broker truth is unreadable or mismatched.

## Small Capital Intelligence
New package: `optionedge_ai/small_capital/`

Adds:

- capital efficiency score
- affordability check
- capital growth ladder
- A/B/C opportunity bands
- suggested lots/quantity
- defined-risk preference
- restricted complex/undefined-risk strategy handling for small capital

This does not promise profit. It improves capital discipline and avoids capital-draining trades while keeping A/B-grade opportunity pathways open so the system does not become endlessly tradeless.

## Telegram Chart Snapshot Intelligence
New package: `optionedge_ai/chart_snapshot/`

Adds:

- live candle chart snapshot generator
- support/resistance overlay
- entry/SL/target overlay
- pattern annotation support
- Telegram sendPhoto integration through existing notifier
- text-only fallback when image cannot be generated
- local image paths are never shown in Telegram messages

Useful moments:

- setup forming
- trade executed
- trade exited
- chart/candle pattern confirmed
- breakout/breakdown
- support/resistance touch
- SL/target zone update

## Dashboard
Added pages under proper groups:

- `System, Safety & Reports → Broker Truth 2.0`
- `System, Safety & Reports → Telegram Snapshots`
- `Performance & Analytics → Small Capital Intelligence`

Selected-symbol filtering is maintained. Existing professional table/grid readability framework is preserved.

## Excel Report
Added sheets:

- Broker Truth 2.0
- Small Capital Intelligence
- Telegram Chart Snapshots

## Config
Merged/added sections without duplicate top-level keys:

- `broker_truth`
- `small_capital_intelligence`
- `notifications.telegram_chart_snapshots`
- expanded `notifications.telegram_alert_intelligence`

## VS Code Launch Settings
`.vscode/launch.json` is preserved from the user's uploaded file.

## Validation

- Targeted tests: 5 passed
- Full regression: 146 passed, 1 warning
- compileall: passed
- dashboard hard dry-run: passed
- launch.json diff check: passed
- config YAML + duplicate top-key check: passed
