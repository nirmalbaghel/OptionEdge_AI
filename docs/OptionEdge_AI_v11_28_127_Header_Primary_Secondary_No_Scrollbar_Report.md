# OptionEdge_AI v11_28_127 Header Primary/Secondary No-Scrollbar Fix Report

## Summary
Implemented the locked header/avatar visual refinement on top of v11_28_126. The primary header now keeps only the user-approved always-visible controls, while all runtime/context/status chips are available from a professional secondary tray. The secondary tray remains horizontally accessible without showing native browser scrollbars. The user avatar dropdown also avoids visible scrollbars by using a compact layout with hidden native scrollbar fallback only for very small viewport heights.

## Exact base ZIP used
`OptionEdge_AI_v11_28_126_Header_Primary_Secondary_Overflow_Tray.zip`

## User requirement
Primary header must show only:
- Symbol
- Mode filter
- Spot ticker
- Refresh
- Time
- Action icons
- User avatar
- Secondary tray toggle

Everything else must move into the secondary tray. The secondary tray and avatar dropdown must not show ugly visible scrollbars, but content must remain accessible. No unrelated runtime/trading/RBAC/config/VS Code changes were allowed.

## Final primary header item list
- Sidebar/menu toggle already present
- Symbol selector
- Mode filter
- Spot ticker
- Refresh chip
- Time chip
- Action icons: auto-refresh, manual refresh, export, theme, siren, notification
- User avatar
- Secondary tray toggle `»`

## Final secondary tray item list
- Regime
- Mode Status
- Data Truth
- Broker Truth
- Auth
- Scan
- Kite

## Scrollbar-less implementation details
The tray uses an explicit scroller wrapper:

```css
.oeHeaderSecondaryTrayScroller {
  overflow-x: auto;
  overflow-y: hidden;
  scrollbar-width: none;
  -ms-overflow-style: none;
}
.oeHeaderSecondaryTrayScroller::-webkit-scrollbar {
  display: none;
  width: 0;
  height: 0;
}
```

This avoids the wrong `overflow:hidden` approach that would cut content. Fade edge affordances were added so the tray feels professional while remaining scrollable by mouse wheel/touchpad/keyboard focus.

## Avatar dropdown no-scrollbar implementation
The avatar dropdown now uses compact identity/runtime/permission/action sections and hides native scrollbars. Normal desktop height uses `overflow: visible`; small-height fallback keeps content accessible with hidden scrollbar styling.

## Files changed
- `optionedge_ai/realtime_dashboard/html_page.py`
- `tests/test_v11_28_127_header_primary_secondary_avatar_scroll.py`
- `docs/OptionEdge_AI_v11_28_127_Header_Primary_Secondary_No_Scrollbar_Report.md`

## Files intentionally not changed
- `.vscode/launch.json`
- `config/app_config.yaml`
- Trading engines
- Strategy modules
- Broker/Kite modules
- Telegram sending modules
- Risk gates
- Order execution modules
- RBAC/session logic
- Dashboard data contracts

## Tests added
- `tests/test_v11_28_127_header_primary_secondary_avatar_scroll.py`

## Tests run and results
- `python -m compileall -q optionedge_ai tests` — PASS
- `PYTHONPATH=. pytest -q tests/test_v11_28_127_header_primary_secondary_avatar_scroll.py` — PASS
- Focused dashboard regression set — 41 passed

## Safety verification
- Trading untouched: COMPLETE
- Broker untouched: COMPLETE
- Risk untouched: COMPLETE
- Strategy untouched: COMPLETE
- Execution untouched: COMPLETE
- Config untouched: COMPLETE
- `.vscode` untouched: COMPLETE
- Fake data added: NO

## Manual UAT checklist
1. Run VS Code profile: `OptionEdge_AI - ADMIN Direct Dashboard + Auto PAPER Scan`.
2. Test at 1366px, 1600px, and 1920px.
3. Confirm primary header only has Symbol, Mode filter, Spot, Refresh, Time, action icons, User avatar, and `»`.
4. Confirm `»` opens the runtime context tray.
5. Confirm tray contains Regime, Mode, Data Truth, Broker Truth, Auth, Scan, and Kite.
6. Confirm no visible horizontal scrollbar in tray.
7. Confirm tray remains scrollable through touchpad/wheel/keyboard focus when content overflows.
8. Confirm `«`, outside click, and Escape close the tray.
9. Confirm avatar dropdown has no visible scrollbar and content is not cut.
10. Confirm Spot tooltip still carries detailed context.
11. Confirm no page/title overlap and no unnecessary nested scrollbars.

## Limitations
Real Windows Chrome/Edge visual UAT cannot be executed from this container. Manual UAT on the user machine is still required for pixel-level confirmation.

## Phase completion verification checklist
| Requirement | Status | Evidence |
|---|---|---|
| Primary header contains only approved primary items | COMPLETE | `html_page.py`, `test_v11_28_127_header_primary_secondary_avatar_scroll.py` |
| Secondary status chips moved to tray | COMPLETE | `html_page.py`, tests |
| Secondary tray has no visible scrollbar | COMPLETE | CSS contract + tests |
| Secondary tray content remains accessible | COMPLETE | `overflow-x:auto`, hidden-scrollbar CSS |
| Avatar dropdown no visible scrollbar | COMPLETE | CSS contract + tests |
| Avatar content not cut by overflow hidden | COMPLETE | `overflow:visible`, small-height fallback |
| Spot tooltip preserved | COMPLETE | existing tooltip functions retained |
| TIME/REFRESH readable | COMPLETE | primary row chip contract retained |
| No unrelated modules changed | COMPLETE | file change scope |
| Browser manual UAT | NOT VERIFIABLE | container limitation |
