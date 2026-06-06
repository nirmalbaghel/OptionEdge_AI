# OptionEdge_AI v11.28.84 — Backtest Kite CSV Input Contract

Base: v11.28.83 Backtest Replay Pro + Date Backtest rebuild.

## Purpose

Locks Date Backtest and Backtest Replay Pro to the practical input model used by the dashboard:

`selected symbol + selected date + matching 1-minute Kite candle CSV`

Expected files:

- `data/historical/NIFTY_<YYYY-MM-DD>_1m_kite.csv`
- `data/historical/BANKNIFTY_<YYYY-MM-DD>_1m_kite.csv`

Required columns:

- `date`
- `open`
- `high`
- `low`
- `close`
- `volume`

## Implemented

- Kite historical fetcher now writes the primary `_1m_kite.csv` file and a legacy `_1m.csv` alias.
- Date Backtest and Backtest Replay Pro prefer `_1m_kite.csv` and validate symbol/date-matching data before replay.
- Wrong-date or invalid CSV files are not silently accepted.
- Dashboard payload exposes an explicit `input_contract` with expected file, required columns, source status, and exact-options availability.
- Dashboard UI now shows `Kite 1m CSV` as Candle Source and uses `Fetch / Download Kite Data` wording.
- Fetch button uses Kite historical data endpoint, stores the runtime file, downloads the CSV, then runs the relevant page if fetch succeeds.
- Added `/api/backtest-input-status` for selected-symbol/date CSV validation.
- Pages remain honest: exact options backtest is not fabricated from index candles. If option premium/chain history is absent, the pages show proxy/index replay mode.

## Validation

- `python -m compileall -q optionedge_ai` passed.
- `pytest -q tests/test_patch84_kite_csv_backtest_input_contract.py tests/test_patch83_backtest_replay_pages.py` passed.
- User-provided `BANKNIFTY_2026-05-29_1m_kite.csv` was copied into a test historical folder and replayed successfully:
  - status: OK
  - source candles: 366 session candles after configured session filter
  - timeline checkpoints: 114
  - day direction: BEARISH
