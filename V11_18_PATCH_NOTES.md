# OptionEdge_AI v11.18 — Trade Lifecycle Safety & Duplicate Position Guard

This patch hardens PAPER/SHADOW/RESTRICTED/LIVE trade lifecycle safety.

## Key fixes

- Deterministic trade signatures for every options spread/strategy plan.
- Pre-execution duplicate guard shared by PAPER and LIVE modes.
- Exact duplicate leg blocking.
- Same strategy + same instrument blocking.
- Same direction exposure blocking unless pyramiding is explicitly enabled.
- Opposite direction exposure blocking unless a close/flip policy is implemented.
- Configurable cooldown after same signal / entry / exit.
- Parent trade and child-leg visibility via trade_signature metadata.
- Open position state now stores trade_signature, exposure_signature, direction and strategy_family.
- Duplicate-block events are logged to `data/positions/duplicate_trade_guard_events.jsonl` and `data/logs/duplicate_trade_guard/`.
- Dashboard open-position rows are consolidated by trade signature to avoid 100s of repeated parent rows.
- SQLite trade_audit schema now includes trade_signature, exposure_signature, direction, strategy_family.
- `.vscode/launch.json` includes `OptionEdge_AI - Refresh Zerodha Instruments`.

## Conservative defaults

Pyramiding/add-to-winner are disabled by default. Max open trades per instrument = 1, total = 2.
