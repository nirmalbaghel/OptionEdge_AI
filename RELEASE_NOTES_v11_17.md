# OptionEdge_AI v11.17 — Professional Trade Book & Contract Visibility

This patch fixes the dashboard's biggest trader-visibility gap: every trade/decision now clearly shows what was bought, what was sold, exact strike, expiry, CE/PE, tradingsymbol, quantity and entry price.

## Added

- Professional Trade Book contract visibility.
- Trade Legs / Contract Details table on Trades & Executions page.
- Option Contract Legs panel on Trade Detail page.
- Strike-selection legs are linked to decision_id and trade_id.
- SQLite trade_legs and position-state legs are also supported.
- Trade/decision/execution/candidate/rejection rows now carry leg_summary, buy_legs, sell_legs, strikes, expiry, option_types and tradingsymbols where available.
- Trade Detail now aggregates decision, execution, alert, lifecycle and exact option-leg history.

## Why

A dashboard that only says `BANKNIFTY bear_put_spread` is not enough for options trading. A professional options dashboard must answer:

- Which strike was bought?
- Which strike was sold?
- CE or PE?
- Which expiry?
- What was the tradingsymbol?
- What quantity and price?
- What are the greeks if available?

## Compatibility

- Existing filters preserved.
- Existing `.vscode/launch.json` profiles preserved.
- Required `OptionEdge_AI - Refresh Zerodha Instruments` debug profile retained.
