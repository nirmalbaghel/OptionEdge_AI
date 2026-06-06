# OptionEdge_AI v11.28.17 - Symbol-Scoped Professional Dashboard Normalization

This patch normalizes the dashboard so selected-symbol views are explicit, professional, and easier to read across screen sizes.

## Improvements

- Default dashboard symbol is now `NIFTY` instead of broad `ALL`, with `ALL / Comparison` available only when intentionally selected.
- Every dashboard page now receives a selected-symbol scope banner showing symbol, mode, and date range.
- Primary decision, mood, capital, exit, missed-opportunity, replay, and scanner pages filter visible rows by selected symbol on the client side.
- Trade Approval Queue now uses a professional card/grid layout for multiple pending approvals instead of a confusing single card/table presentation.
- Small Capital Mode now includes a selected-symbol command panel showing risk budget, safe quantity, preferred setup, and permission state.
- Market Mood now has a selected-symbol hero panel plus clearly scoped chart/prediction records.
- Exit Intelligence now uses a clear empty-state panel when no selected-symbol position or exit event exists.
- Missed Opportunity Review now uses a clear empty-state panel and links the user toward replay workflow.
- Daily P&L / Risk keeps selected-symbol P&L cards and renders readiness checks as readable professional validation cards.
- Backtest Replay Pro and Real Option Premium Replay now include symbol/date controls and same-page data download actions.
- Responsive layout now keeps small cards horizontal when space allows and stacks large data panels vertically on smaller screens.
- Removed third-party platform naming from dashboard text.

## Safety

This patch is dashboard/reporting only. It does not bypass risk gates, small-capital rules, Telegram confirmation, PAPER/LIVE separation, or execution safeguards.
