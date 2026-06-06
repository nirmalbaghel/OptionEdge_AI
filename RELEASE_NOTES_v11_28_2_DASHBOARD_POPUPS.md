# OptionEdge_AI v11.28.2 Dashboard Trade Popup Hotfix

## Purpose
Adds dashboard popups when the system approves/executes a trade entry and when a trade exits/closes/partial-exits.

## Implemented
- Entry popup for approved trades with institutional quality score >= 85.
- Entry popup for execution/order events.
- Open-position popup when new position appears on dashboard.
- Exit popup for position lifecycle events: TRADE_CLOSED, EXIT, SQUAREOFF, PARTIAL_EXIT.
- Exit popup for recent exit order / partial exit records.
- Closed trade popup when trade status closes or exit_time appears.
- One-time popup memory using browser localStorage to avoid repeated popups on every refresh.
- Popup includes symbol, strategy, timestamp, trade id, score, action, P&L and reason/explanation.
- Lightweight audio beep attempt where browser allows it.

## Files changed
- optionedge_ai/realtime_dashboard/html_page.py

## Notes
Browser autoplay policies can block sound until the user interacts with the page. Visual popups work without user interaction.
