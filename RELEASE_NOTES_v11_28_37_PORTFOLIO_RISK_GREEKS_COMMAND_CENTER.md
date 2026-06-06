# OptionEdge_AI v11.28.37 — Portfolio Risk & Greeks Command Center

## Purpose
This patch upgrades OptionEdge_AI from single-trade risk checks to portfolio-level risk governance without breaking the existing trading flow. The same Portfolio Risk & Greeks Command Center is used by PAPER and LIVE modes.

## Added / Improved
- Upgraded `optionedge_ai/portfolio/portfolio_risk_monitor.py` instead of creating a disconnected duplicate risk path.
- Added `PortfolioGreeksCommandCenter` under the existing portfolio package.
- Added portfolio-level hard gates:
  - max portfolio heat
  - max same-expiry concentration
  - max negative theta
  - max absolute gamma
  - max absolute vega
  - max correlated index exposure
  - daily loss risk
  - gap shock risk
  - broker portfolio truth unreadable fail-closed behavior
- Added stress tests:
  - spot -1%, -2%, +1%, +2%
  - IV +10%, IV -10%
  - combined gap + vol shock scenarios
- Added exposure breakdown:
  - symbol-wise exposure
  - expiry-wise exposure
  - strategy-wise exposure
- Extended `PortfolioRiskSnapshot` so dashboard/Excel can show risk fields reliably.
- Existing `Capital / Greeks` dashboard page has been upgraded into `Portfolio Risk & Greeks Command Center` instead of adding a random new page.
- Preserved current professional dashboard table/grid readability.
- Added Excel sheets for portfolio risk, exposure and stress.
- Preserved uploaded `.vscode/launch.json`.

## Validation
- Targeted Portfolio Risk tests: 3 passed
- Full regression: 156 passed, 1 warning
- Compileall: passed
- Dashboard hard dry-run: passed
- launch.json diff check: passed
- Config YAML parse check: passed
