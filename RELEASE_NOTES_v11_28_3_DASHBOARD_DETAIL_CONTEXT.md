# OptionEdge_AI v11.28.3 Dashboard Detail + Context Hotfix

## Added
- Click any trade/decision/option row to open a right-side full Trade Detail Drawer.
- Drawer shows trade id, symbol, strategy, leg summary, entry/current price, qty, P&L, SL/target fields when present, MTF/quality/action, why trade was taken/rejected, risk approval/rejections, exit lifecycle, and post-trade failure analysis.
- Added Institutional Market Context dashboard page.
- Auto-loads uploaded CSV context files from `data/logs`: `fii_dii_cash.csv`, `global_context.csv`, `manual_events.csv`, `participant_derivatives.csv`.
- Adds context KPIs: FII cash, DII cash, participant bias, global risk bias, high-impact events.

## Behavior
- Context files are dashboard/risk-awareness context only. They do not force trades.
- Existing symbol-wise filtering and hard MTF institutional trade approval logic remain intact.

## Validation
- `python -m compileall optionedge_ai` passed.
