# OptionEdge_AI v11.28.23 - Live Safety Completion & Collapsible Sidebar

This patch completes the items that were previously partial/not fully covered in v11.28.22.

## Completed

- Regime-wise strategy edge analytics with explicit regime matrix.
- Order lifecycle state machine.
- Fill verification and partial-fill visibility.
- SL/target placement verification status.
- Forced broker sync command endpoint and dashboard command recorder.
- Premium candle path estimator for intrabar SL/target ambiguity.
- One-click current-symbol report endpoint.
- Persistent reject-and-mute setup store.
- Telegram actions: PAPER_ONLY, REDUCE_QTY, DETAILS, MUTE_SETUP interpretation.
- Chart snapshot SVG generation for approval context.
- Explicit revenge-trade detector and loss-streak cooling.
- Learning proposal store and approval workflow foundation.
- Event-risk calendar loader from local CSV files.
- Kill-switch dashboard command gateway.
- Collapsible sidebar with persistent browser preference.

## Safety notes

Dashboard commands are recorded as safe command intents. Destructive broker actions such as square-off still require execution-layer/manual confirmation.

## Validation

- Python compile passed.
- Dashboard JavaScript syntax check passed.
- v11.28.23 tests passed.
