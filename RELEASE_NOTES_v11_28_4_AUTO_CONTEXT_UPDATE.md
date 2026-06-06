# OptionEdge_AI v11.28.4 - Auto Institutional Context Update

This hotfix fixes the previous manual-file workflow. The FII/DII, participant derivatives, global context, and event context files are no longer dashboard-only static files.

## Added

- `optionedge_ai/external_context/auto_context_updater.py`
- CLI flag: `--refresh-context`
- Startup auto-refresh using `auto_context_update.run_on_start`
- Trading-cycle refresh gate using `auto_context_update.run_before_cycle`
- Dashboard refresh integration using `auto_context_update.run_on_dashboard_refresh`
- Status file: `data/state/external_context_update_status.json`
- Dashboard card showing external context auto-update status

## Auto-updated files

- `config/fii_dii_cash.csv`
- `config/participant_derivatives.csv`
- `config/global_context.csv`
- `config/manual_events.csv` when `auto_context_update.manual_events_url` is configured
- mirrored dashboard copies under `data/logs/`

## Important note

`manual_events.csv` cannot be reliably invented by the system. If no economic-calendar API/CSV URL is configured, the updater preserves the last good file and shows `UNCHANGED_LAST_GOOD`. This avoids daily manual editing for market data while keeping news/event risk honest.
