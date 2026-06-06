# OptionEdge_AI v11.28.46 — Option Chain Pro UI Repair

## Purpose
This patch corrects the v11.28.45 Options Intelligence dashboard presentation issue where the new Option Chain Pro page inherited too much of the existing dashboard's compact/strict-grid styling. The result was functionally present but visually not aligned with the approved professional OptionEdge_AI mockups.

## What changed

### 1. Isolated Options Intelligence visual theme
- Added `optionedge_ai/realtime_dashboard/options_intelligence_theme.py`.
- The Option Chain Pro UI now has a dedicated scoped CSS theme instead of relying on the existing generic dashboard table/grid styling.
- The theme is activated only for:
  - `optionchainpro`
  - `optionmarketmood`
  - `strikeinsights`
- Existing dashboard pages retain their current grid/table readability standard.

### 2. Full-width professional layout for Option Chain Pro
- The Options Intelligence pages now expand beyond the older compact content width.
- The main table and right-side intelligence panel use a two-column professional desktop layout when screen width allows.
- The intelligence panel is sticky, wider, and better structured.
- Table cells preserve option-chain readability with nowrap numeric alignment and controlled horizontal scroll.

### 3. Mockup-aligned option-chain components
- Dedicated option toolbar with expiry/status pills and OI/Greeks toggle.
- Better CALLS / STRIKE / PUTS header treatment.
- ATM strike visual emphasis.
- OI pressure legends and ATM footer badge.
- Bottom metric cards styled closer to the approved mockups.
- Right intelligence panel uses clearer card rows, icons, confidence rendering, simple explanation and tags.

### 4. Dynamic-data safety preserved
- No fake/dummy strike rows were added.
- If only 1–2 dynamic rows are available from the live/pipeline data, the page now clearly states that the full ladder will expand automatically once live option-chain capture supplies more strikes.
- PAPER and LIVE behavior remains observe-only for this intelligence layer unless promoted through future governance.

## Files changed
- Added: `optionedge_ai/realtime_dashboard/options_intelligence_theme.py`
- Modified: `optionedge_ai/realtime_dashboard/html_page.py`
- Added test: `tests/test_v11_28_46_options_chain_pro_ui_repair.py`

## Validation
- Python compile check passed for all `optionedge_ai/**/*.py` files.
- Options Intelligence regression tests passed.
- Dashboard normalization and selected-symbol scope tests passed.
- New UI isolation tests passed.

## Test command used
```bash
pytest -q tests/test_v11_28_45_options_intelligence_dashboard.py \
          tests/test_v11_28_46_options_chain_pro_ui_repair.py \
          tests/test_v11_28_21_professional_dashboard_normalization.py \
          tests/test_v11_28_17_dashboard_symbol_scope.py
```

Result: `11 passed`.
