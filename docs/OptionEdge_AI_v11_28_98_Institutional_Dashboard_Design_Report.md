# OptionEdge_AI v11_28_98 Institutional Dashboard Design Implementation Report

## Final status

`PATCH_COMPLETED_AND_TESTED_IN_SANDBOX`

Scope completed: **Institutional Dashboard Shell + Navigation Recovery + Screenshot-Driven Dark Terminal Design Foundation**.

This patch was built on top of `v11_28_97_Phase_Report_Alignment_Dashboard_Recovery`. It focuses only on dashboard UI/UX shell, navigation correctness, and the screenshot-inspired institutional design foundation. It does **not** change trading decision engines, broker/order execution, Telegram delivery, Kite connectivity, Zone/OI intelligence, risk approval, or PAPER/LIVE governance.

## User requirement handled

The uploaded design concept asked for a compact professional dark trading-terminal UI using the screenshots as visual source of truth. The required visual targets were:

- dark navy/black institutional terminal theme;
- compact high-density cards and tables;
- OptionEdge_AI branding;
- global header with symbol/mode/data truth/broker truth context;
- grouped left sidebar;
- sidebar search;
- trading-war-room style command page;
- decision-truth style journey page;
- backtest-truth/trade-autopsy page;
- login/registration page style consistency;
- user-management/RBAC visual consistency;
- no fake/dummy runtime market data.

## What changed

### 1. Institutional terminal design system added

A screenshot-driven CSS token layer was added inside `html_page.py`:

- dark navy/black background;
- dark blue-gray cards;
- compact card spacing;
- thin blue-gray borders;
- green/amber/red/blue/purple status semantics;
- terminal-style typography using tabular numbers;
- compact buttons and status badges;
- improved table density, sticky headers, row hover and status-cell styling;
- responsive grid fallbacks for 1366px+ screens.

### 2. Dashboard default theme changed to dark

`DASHBOARD_HTML` now starts with:

```html
<html lang="en" data-theme="dark">
```

`config/app_config.yaml` now uses:

```yaml
dashboard_server:
  theme_default: dark
```

### 3. Sidebar rebuilt as controlled grouped navigation

The old noisy visible sidebar was replaced at runtime by a controlled institutional group map:

- COMMAND
- MARKET & DATA
- DECISION & RISK
- BACKTEST & REPLAY
- DATA TRUTH & BROKER TRUTH
- ALERTS & NOTIFICATIONS
- REPORTS & EXPORTS
- ADMIN & SETTINGS
- SYSTEM & DIAGNOSTICS

Every visible nav item is checked in tests to have a matching `page-*` section.

### 4. Sidebar search added

A sidebar search input was added:

```html
<input id="sidebarMenuSearch" placeholder="Search menus..." />
```

It filters visible page links only. It does not call broker APIs, data APIs, trading logic, refresh logic, or the decision pipeline.

### 5. New Trading War Room / Command Center page added

New page id:

```text
tradingwarroom
```

Renderer:

```text
optionedge_ai/realtime_dashboard/page_renderers/institutional_terminal_pages.py::render_trading_war_room_page
```

The page includes the required design sections:

- Market Context
- Option Chain Mini
- Regime & Volatility
- Key Levels
- Decision Journey Timeline
- Strategy Construction
- Payoff Profile slot
- Executable Pricing Truth
- Next Action
- Risk Status
- Open Position Truth
- Broker Truth
- Alerts & Notifications
- Session Info
- Loss Attribution YTD
- Decision Latency
- Published Truth Notices
- About Published Truth

All sections are read-only and wait for published truth. No sample SPY/NIFTY values, fake prices, fake P&L, or dummy live rows were added.

### 6. New Backtest Truth & Trade Autopsy page added

New page id:

```text
backtestautopsy
```

Renderer:

```text
optionedge_ai/realtime_dashboard/page_renderers/institutional_terminal_pages.py::render_backtest_trade_autopsy_page
```

The page includes the required design sections:

- prominent proxy/partial premium-data warning banner;
- Backtest Truth Mode;
- Data Availability;
- Production Path Used;
- Executable Pricing Used;
- Selected Expiry / Strike;
- Trade Outcome;
- Primary Loss Reason;
- Secondary Loss Reasons;
- Recommendation;
- Next Fix Area;
- Trade Details & Loss Attribution Table;
- Trade Autopsy Timeline;
- export/report controls.

No fake backtest result, fake trade, fake strike, fake premium, or fake P&L was added.

### 7. Existing Decision Truth Journey visual alignment improved

The new CSS layer gives the existing `decisiontruth` page a compact screenshot-like institutional terminal appearance while preserving its existing data-element IDs and JavaScript population path.

### 8. Login page visual consistency improved safely

Only icon text was normalized away from emoji-style marks. The login flow, auth logic, safe config writer, session runtime manager and RBAC logic were not changed.

## Files added

```text
optionedge_ai/realtime_dashboard/page_renderers/institutional_terminal_pages.py
tests/test_v11_28_98_institutional_dashboard_design.py
docs/OptionEdge_AI_v11_28_98_Institutional_Dashboard_Design_Report.md
```

## Files modified

```text
config/app_config.yaml
optionedge_ai/realtime_dashboard/html_page.py
optionedge_ai/realtime_dashboard/page_registry.py
optionedge_ai/realtime_dashboard/auth/login_page.py
```

## Exact classes/functions added

```text
render_trading_war_room_page
render_backtest_trade_autopsy_page
_empty_truth_note
```

## Existing files intentionally not changed

```text
.vscode/launch.json
optionedge_ai/intelligence/*
optionedge_ai/orchestration/*
optionedge_ai/broker/*
optionedge_ai/orders/*
optionedge_ai/alerts/*
```

## Safety proof

```text
Broker/Kite calls added: NO
Order placement added: NO
Telegram send added: NO
Dashboard historical fetch added: NO
Trading decision pipeline changed: NO
Risk gate changed: NO
Zone/OI engine changed: NO
Fake runtime market data added: NO
Hardcoded fake trade/P&L/spot/strike added: NO
.vscode/launch.json preserved exactly: YES
```

`.vscode/launch.json` SHA-256:

```text
301472dc36530d64a82b6e4675083e5a973f203d3fabec868cfdbc588279dc8f
```

## Tests run

```bash
python -m compileall -q optionedge_ai tests
```

Result: `PASS`

```bash
PYTHONPATH=. pytest -q tests/test_v11_28_98_institutional_dashboard_design.py
```

Result: `4 passed`

```bash
PYTHONPATH=. pytest -q tests/test_v11_28_97_phase_report_alignment_dashboard_auth_nav.py tests/test_final_hardening_dashboard_safety.py tests/test_v11_28_98_institutional_dashboard_design.py
```

Result: `15 passed`

```bash
PYTHONPATH=. pytest -q tests/intelligence tests/dashboard tests/replay tests/safety tests/test_v11_28_98_institutional_dashboard_design.py
```

Result: `78 passed`

```bash
PYTHONPATH=. pytest -q tests/test_phase*.py
```

Result: `247 passed`

```bash
PYTHONPATH=. pytest -q tests/test_capital_consistency_guard.py tests/test_chart_entry_exit_integration.py tests/test_chart_intelligence.py tests/test_console_capture.py tests/test_decision_truth_guard_hard_blocks.py tests/test_final_hardening_candlestick_chart.py tests/test_final_hardening_dashboard_safety.py tests/test_final_hardening_instrument_readiness.py tests/test_final_hardening_logrouter_flush.py tests/test_institutional_proof_layer.py tests/test_manual_command_noop.py tests/test_notifications.py tests/test_pipeline.py tests/test_sqlite_trade_audit.py tests/test_unified_recovery_restart_truth.py tests/test_unified_schema_contract_truth.py tests/test_unified_time_truth_v11_28_56.py
```

Result: `49 passed`

```bash
PYTHONPATH=. pytest -q tests/test_v11_28_1*.py tests/test_v11_28_2*.py tests/test_v11_28_3*.py
```

Result: `115 passed`

```bash
PYTHONPATH=. pytest -q tests/test_v11_28_4*.py tests/test_v11_28_5*.py tests/test_v11_28_6*.py tests/test_v11_28_7*.py tests/test_v11_28_8*.py tests/test_v11_28_9*.py tests/test_v11_10_professional_intelligence.py tests/test_v11_11_dashboard_integration.py tests/test_v11_12_live_chart_cockpit.py tests/test_v11_13_dashboard_ux.py tests/test_v11_15_trade_book_mtm_dashboard.py tests/test_v11_18_duplicate_trade_guard.py tests/test_v11_19_dashboard_after_hours.py
```

Result: `98 passed`

```bash
PYTHONPATH=. pytest -q tests/test_patch*.py tests/test_v6_option_chain_greeks.py tests/test_validation_dashboard.py
```

Result: `22 passed`

Total chunked regression coverage observed: `609 passed`.

## Known limitation

This patch implements the screenshot-driven **dashboard shell/design foundation** and the requested primary page shells without faking live data. Some page sections are prepared as truth slots and will populate only when the corresponding backend publishes rows. This is intentional and safer than hardcoding sample values.

## How to verify locally

1. Extract the ZIP.
2. Open in VS Code.
3. Run:

```text
OptionEdge_AI - Browser Dashboard Server
```

or:

```text
OptionEdge_AI - Continuous Paper + Browser Dashboard
```

4. Open dashboard.
5. Verify:

```text
- Default dark terminal UI is active.
- Sidebar groups match the institutional grouping.
- Sidebar search filters page links.
- Command Center opens Trading War Room.
- Backtest Truth & Trade Autopsy opens from Backtest & Replay.
- Decision Truth Journey opens its own page.
- User Management opens its own page.
- No old black/clutter sidebar group dump appears.
- No page click leaves the previous page stuck visible.
```

## Final verdict

```text
v11_28_98 = Institutional dashboard design foundation + navigation recovery patch
Trading engine status = unchanged
Broker/order status = unchanged
PAPER mode safety = preserved
LIVE status = unchanged / not newly enabled
```
