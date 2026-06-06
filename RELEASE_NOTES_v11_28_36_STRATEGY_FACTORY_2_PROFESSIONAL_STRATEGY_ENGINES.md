# OptionEdge_AI v11.28.36 — Strategy Factory 2.0 Professional Strategy Engines

## Purpose
This patch upgrades the old strategy-profile list into a professional Strategy Factory layer with dedicated engines for every supported strategy family. It preserves the existing decision flow and adds strategy-specific governance before strike selection for both PAPER and LIVE paths.

## Highlights
- Added `optionedge_ai/strategies/base_strategy.py` with shared strategy contracts, rule specs, evaluation output, and live-chain leg-construction helpers.
- Added dedicated strategy engines for directional spreads, credit spreads, iron structures, calendars/diagonals, ratio/backspread, long volatility, gamma scalping, OI breakout, IV-expansion breakout, expiry pinning, VRP harvesting, and synthetic future arbitrage.
- Added `StrategyFactoryEngine` common gate used before strike selection in the main decision pipeline.
- Complex strategies are no longer treated as profile names only; every strategy declares market condition, volatility condition, skew condition, expiry suitability, entry trigger, exit trigger, risk model, max-loss model, margin model, liquidity rule, repair rule, and when-not-to-trade rules.
- Strategy Factory is wired into candidate governance and strike construction without replacing the current flow.
- Added dashboard page: `Performance & Market Analysis → Strategy Factory 2.0` with selected-symbol filtering and professional readable tables.
- Added Excel report sheet: `Strategy Factory 2.0`.
- Preserved the existing professional dashboard table/grid design and `.vscode/launch.json`.

## Safety Behavior
- Same Strategy Factory gate is used in PAPER and LIVE.
- Missing dedicated engine fails closed in production modes.
- Unsupported regime, missing far expiry for calendar/diagonal, weak chain liquidity, unsafe strategy context, and strategy-engine score below threshold block candidate progression before strike selection.
- Final execution still goes through existing data truth, volatility, POP/EV, capital, lot-size, smart execution, broker truth, and risk gates.

## Validation
- Targeted Strategy Factory tests: 4 passed.
- Full regression: 153 passed, 1 warning.
- `compileall`: passed.
- Dashboard hard dry-run: passed.
- `.vscode/launch.json` diff check: passed.
- Config YAML and duplicate top-key check: passed.
