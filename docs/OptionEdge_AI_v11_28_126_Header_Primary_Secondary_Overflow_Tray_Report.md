# OptionEdge_AI v11_28_126 — Header Primary/Secondary Overflow Tray Report

## Summary
Implemented a professional primary/secondary top-header pattern so narrow desktop widths do not force all runtime chips into one cramped row.

## Base ZIP
`OptionEdge_AI_v11_28_125_Final_Header_Avatar_Visual_Guard.zip`

## Architecture Decision
The top header must keep only primary controls visible by default. Secondary context is exposed through an explicit professional `»` control and hidden again through `«`, outside click, or Escape.

## Fixed User Concern
- Too many header items were creating a cramped/unprofessional layout.
- Secondary items should not disappear permanently; they should be available on demand.
- A professional `» / «` style affordance was requested.

## Implementation
### Primary Header
Kept compact and visible:
- Sidebar toggle
- Symbol filter
- Mode filter
- Spot ticker
- Mode
- Data Truth
- Broker Truth
- Auth
- Scan
- Refresh
- Time
- Action icons
- User avatar

### Secondary Header Tray
Added expandable tray with horizontally scrollable professional layout:
- Regime
- Kite
- Auth
- Scan
- `«` collapse button

At narrow widths, Regime and Kite are removed from the primary row and available in the tray.

## Files Changed
- `optionedge_ai/realtime_dashboard/html_page.py`
- `tests/test_v11_28_126_header_primary_secondary_overflow.py`
- `docs/OptionEdge_AI_v11_28_126_Header_Primary_Secondary_Overflow_Tray_Report.md`

## Safety
- Trading engine changed: NO
- Strategy logic changed: NO
- Broker/Kite integration changed: NO
- Telegram changed: NO
- Risk gates changed: NO
- Order execution changed: NO
- Dashboard data contracts changed: NO
- Single `config/app_config.yaml` architecture changed: NO
- `.vscode/launch.json` changed: NO
- RBAC/session behavior changed: NO
- Fake data added: NO

## Tests Run
```text
python -m compileall -q optionedge_ai tests
pytest -q tests/test_v11_28_126_header_primary_secondary_overflow.py \
          tests/test_v11_28_125_header_avatar_final_visual_guard.py \
          tests/test_v11_28_124_header_avatar_visual_correction.py \
          tests/test_v11_28_123_header_render_avatar_fix.py \
          tests/test_v11_28_120_header_tooltips_scrollbars.py \
          tests/test_v11_28_119_user_avatar_rbac_session_sync.py \
          tests/test_v11_28_118_single_config_profile_auth.py
```

Result:
```text
35 passed
```

## Phase Completion Verification
| Requirement | Status | Evidence |
|---|---:|---|
| Primary header remains compact | COMPLETE | `html_page.py`, `.oe-topbar-v101`, `.oe-header-more-btn` |
| Secondary items available on demand | COMPLETE | `#oeHeaderOverflowTray`, `toggleHeaderSecondary()` |
| `» / «` control implemented | COMPLETE | `#oeHeaderMoreBtn`, `#oeHeaderLessBtn` |
| Secondary tray horizontally scrollable | COMPLETE | `.oe-header-overflow-tray { overflow-x:auto }` |
| Regime/Kite not permanently lost | COMPLETE | `#oeTrayRegimeChip`, `#oeTrayKiteStatusChip` |
| Header values refresh into tray | COMPLETE | `set('oeTrayRegime', regime)`, `set('oeTrayKiteStatus', kiteStatus)` |
| No trading/risk/broker changes | COMPLETE | Dashboard shell-only changes |
| Tests added/run | COMPLETE | `tests/test_v11_28_126_header_primary_secondary_overflow.py`, 35 passed |

## Limitation
Real Windows Chrome/Edge visual UAT still needs to be performed on the user machine because this environment cannot operate the user's local browser.
