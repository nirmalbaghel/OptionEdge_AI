# OptionEdge_AI v11.28.81 - Clean Runtime Baseline

Base: v11.28.80 parallel fast scan pipeline.

Purpose:
- Ship a fresh runtime baseline with no historical logs, no old SQLite DB rows, no stale dashboard exports, no prior paper trades, no old open positions, no historical candle/replay rows, and no cached runtime analysis data.
- Preserve source code, config structure, launch profiles, dashboard code, and runtime folders.
- Keep external-context CSV files header-only so the next run starts from 0 analysis rows and auto-update can refill them with fresh data.

Cleaned:
- data/optionedge_ai.db removed.
- data/logs/* runtime CSV/JSON/LOG files removed.
- data/reports/* generated reports removed.
- data/state/* runtime state removed.
- data/positions/* old positions/events removed and reset to no open positions.
- data/capital/* old paper wallet state removed; it will be recreated from configured capital on first run.
- data/historical/* old market/replay data removed.
- data/instruments/* old instrument cache removed; refresh instruments again before running market scan.
- config/fii_dii_cash.csv, config/participant_derivatives.csv, config/global_context.csv, config/manual_events.csv reset to header-only.

Important:
- This patch intentionally has zero prior analysis rows. Run instrument refresh and external context refresh before/at startup as needed.
- User credentials remain outside the shared ZIP/local-only.
