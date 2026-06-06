# OptionEdge_AI v11.28.5 - Professional Dashboard, Rejection Language and Position View Hotfix

## What changed

### 1. Professional rejection language
- Added stable rejection categories for:
  - TRADE_QUALITY_BELOW_THRESHOLD
  - CANDLE_CONFIRMATION_MISSING
  - FAKEOUT_RISK_HIGH
  - PREDICTION_CONFLICT
  - PREDICTION_WAIT_SIGNAL
  - TREND_NOT_CONFIRMED
- Dashboard now converts old UNKNOWN / UNCLASSIFIED_REJECTION rows into simple professional English where the raw reason is clear.
- Trading approval thresholds are not loosened. This is an explanation and dashboard clarity fix, not a risky execution change.

### 2. Vertical dashboard layout
- Added a vertical layout hotfix to reduce page-level horizontal scrolling.
- KPI cards, two-column panels and three-column panels now stack vertically for easier reading.
- Tables stay inside their own scroll container instead of forcing the entire page to scroll horizontally.
- Long table text wraps cleanly.

### 3. Current Position page
- Added a new navigation page: Current Position.
- Shows active/open position cards with:
  - Strategy
  - Trade ID
  - Instrument
  - Status
  - Entry time
  - Entry price
  - Current price
  - Quantity
  - Realized P&L
  - Unrealized P&L
  - Net P&L
  - Expiry
  - Strikes
  - Option types
  - Leg summary
- Added separate tables for:
  - Open / active positions
  - Trade legs and strike details
  - Entry, exit and position lifecycle
- Rows remain clickable to open the existing full trade detail drawer.

## Files changed
- optionedge_ai/decisioning/rejection_classifier.py
- optionedge_ai/realtime_dashboard/data_service.py
- optionedge_ai/realtime_dashboard/html_page.py

## Validation
- Python compile check passed.
- JavaScript syntax check passed with Node.
- Targeted tests passed:
  - tests/test_v11_2_eligibility_rejection.py
  - tests/test_v11_15_trade_book_mtm_dashboard.py
  - tests/test_v11_13_dashboard_ux.py
