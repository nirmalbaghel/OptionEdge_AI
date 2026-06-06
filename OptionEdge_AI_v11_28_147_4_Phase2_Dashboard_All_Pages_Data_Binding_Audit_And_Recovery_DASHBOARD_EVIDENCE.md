# Dashboard Evidence v11_28_147_4

## Root problem statement
Dashboard pages could remain blank or misleading even when `/api/summary` and visibility-health had real rows. Earlier v147.3 focused mainly on Trading War Room / Command Center; this patch expands diagnostics to all registry pages and Live Chart Cockpit.

## Known error closure
- Failed to fetch: Live Chart Cockpit fetch path now shows visible diagnostic text with endpoint/error guidance instead of silently blanking.
- min() arg is an empty sequence: empty candle arrays and chart diagnostics are handled safely without creating fake chart rows.
- Live Chart Cockpit candle missing: exact old message source was replaced/enriched with structured diagnostic panel fields.

## API endpoints added/enhanced
- Added `/api/dashboard/page-health`.
- Enriched `/api/dashboard/render-health` with global all-page and Live Chart Cockpit fields.
- Enriched `/api/summary` with all-page, UI/UX, known-error, and candle diagnostic summaries.

## Live Chart Cockpit treatment
- Page cards changed from side-by-side to vertical stack using `.oe-live-cockpit-stack`.
- Added institutional diagnostic panel: instrument, timeframe, candle rows, candle source, latest candle timestamp, available/missing/skipped timeframes, chart direction/score, trade impact, next action.
- No fake OHLC rows are generated.
- Existing dark theme and card style are preserved.

## Option Chain Pro treatment
Option Chain Pro source/scoped UI rules were preserved. This patch did not redesign its global styles or fabricate option-chain rows.

## Data Truth treatment
All-pages health and binding reports classify Data Truth pages through registry contracts and existing published truth rows. Empty pages are classified as EMPTY_BY_VALID_REASON instead of broken when no real data exists.

## Empty-state contract
Every page must show data if available or a page-specific diagnostic empty state with source/filter details. Blank page is not allowed.

## Filter diagnostic contract
Selected symbol/date/mode filter state is included in page-health and summary diagnostics. Live Chart Cockpit additionally exposes selected instrument/timeframe and available/missing/skipped timeframe diagnostics.

## Dark theme preservation
- Global dark theme was not redesigned.
- Live Chart Cockpit additions use page-scoped `.oe-live-cockpit-*` and `.oe-candle-diagnostic-*` classes.
- Table/grid readability CSS remains present.
- Sidebar grouping and toolbar layout are preserved.

## Limitations
Browser screenshot validation could not be performed in sandbox. Real live candle store validation is not verifiable without Kite/live runtime data.
