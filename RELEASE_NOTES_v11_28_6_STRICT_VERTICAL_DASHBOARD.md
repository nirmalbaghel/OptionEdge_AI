# OptionEdge_AI v11.28.6 Strict Vertical Dashboard Fix

Fixes the remaining dashboard horizontal page-scroll issue.

Changed file:
- optionedge_ai/realtime_dashboard/html_page.py

Main change:
- Top toolbar now wraps at all widths instead of only below 1100px.
- Main app/content/cards/grid/chart containers are clamped to viewport width.
- Cards remain vertically stacked.
- Wide tables scroll inside their own table container, not the whole dashboard page.
- Long text wraps using overflow-wrap:anywhere.
