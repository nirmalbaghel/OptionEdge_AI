# DASHBOARD PAGE INVENTORY v11_28_147_4

Generated from dashboard page registry + monolithic Live Chart Cockpit.

| page_id | label | group | endpoint | binding_status | row_count | ui_ux_status | dark_theme_status | known_error_risk | recommended_action |
|---|---|---|---|---:|---:|---|---|---|---|
| tradingwarroom | Trading War Room / Command Center | COMMAND | `/api/dashboard/page/tradingwarroom` | EMPTY_BY_VALID_REASON | 0 | CONSISTENT_DIAGNOSTIC_EMPTY_STATE | PRESERVED_BY_CONTRACT | LOW | Render page-specific empty state with source/filter diagnostics. |
| backtestautopsy | Backtest Truth & Trade Autopsy | BACKTEST & REPLAY | `/api/dashboard/page/backtestautopsy` | EMPTY_BY_VALID_REASON | 0 | CONSISTENT_DIAGNOSTIC_EMPTY_STATE | PRESERVED_BY_CONTRACT | LOW | Render page-specific empty state with source/filter diagnostics. |
| commandcockpit | Unified Daily Trading Cockpit | Command Center | `/api/dashboard/page/commandcockpit` | BOUND | 29 | CONSISTENT | PRESERVED_BY_CONTRACT | LOW | Render page-specific data. |
| executiontruth | Execution Truth / Order Blotter | Trades & Execution | `/api/dashboard/page/executiontruth` | BOUND | 3 | CONSISTENT | PRESERVED_BY_CONTRACT | LOW | Render page-specific data. |
| positionrisk | Position Risk Monitor | Trades & Execution | `/api/dashboard/page/positionrisk` | BOUND | 7 | CONSISTENT | PRESERVED_BY_CONTRACT | LOW | Render page-specific data. |
| optionchainpro | Option Chain Pro | Options Intelligence | `/api/dashboard/page/optionchainpro` | BOUND | 2 | CONSISTENT | PRESERVED_BY_CONTRACT | LOW | Render page-specific data. |
| zoneoiflow | Zone + OI Flow Intelligence | Options Intelligence | `/api/dashboard/page/zoneoiflow` | BOUND | 29 | CONSISTENT | PRESERVED_BY_CONTRACT | LOW | Render page-specific data. |
| zoneoioverview | Zone/OI/Flow Intelligence Overview | MARKET & DATA | `/api/dashboard/page/zoneoioverview` | BOUND | 29 | CONSISTENT | PRESERVED_BY_CONTRACT | LOW | Render page-specific data. |
| zoneoidecision | Zone/OI Decision Explanation | DECISION & RISK | `/api/dashboard/page/zoneoidecision` | BOUND | 29 | CONSISTENT | PRESERVED_BY_CONTRACT | LOW | Render page-specific data. |
| callputwriting | Call/Put Writing & Covering Monitor | MARKET & DATA | `/api/dashboard/page/callputwriting` | BOUND | 29 | CONSISTENT | PRESERVED_BY_CONTRACT | LOW | Render page-specific data. |
| traporderflow | Trap/Fakeout & Order-flow Risk Monitor | DECISION & RISK | `/api/dashboard/page/traporderflow` | BOUND | 29 | CONSISTENT | PRESERVED_BY_CONTRACT | LOW | Render page-specific data. |
| zoneoiexitimpact | Zone/OI Exit Impact Monitor | DECISION & RISK | `/api/dashboard/page/zoneoiexitimpact` | BOUND | 29 | CONSISTENT | PRESERVED_BY_CONTRACT | LOW | Render page-specific data. |
| zoneoiriskgov | Zone/OI Risk Governance | DECISION & RISK | `/api/dashboard/page/zoneoiriskgov` | BOUND | 29 | CONSISTENT | PRESERVED_BY_CONTRACT | LOW | Render page-specific data. |
| zoneoireplay | Zone/OI Backtest & Replay Visibility | BACKTEST & REPLAY | `/api/dashboard/page/zoneoireplay` | BOUND | 29 | CONSISTENT | PRESERVED_BY_CONTRACT | LOW | Render page-specific data. |
| zoneoidatatruth | Zone/OI Data Truth Coverage | DATA TRUTH & BROKER TRUTH | `/api/dashboard/page/zoneoidatatruth` | BOUND | 29 | CONSISTENT | PRESERVED_BY_CONTRACT | LOW | Render page-specific data. |
| strategyscenario | Strategy Payoff + Scenario Matrix | Options Intelligence | `/api/dashboard/page/strategyscenario` | BOUND | 3 | CONSISTENT | PRESERVED_BY_CONTRACT | LOW | Render page-specific data. |
| backtestreplaytrust | Backtest Replay Pro / Replay Trust | Review & Backtest | `/api/dashboard/page/backtestreplaytrust` | BOUND | 12 | CONSISTENT | PRESERVED_BY_CONTRACT | LOW | Render page-specific data. |
| tradereviewjournal | Trade Review Journal | Review & Backtest | `/api/dashboard/page/tradereviewjournal` | BOUND | 21 | CONSISTENT | PRESERVED_BY_CONTRACT | LOW | Render page-specific data. |
| alertcenter | Alert Center / Siren Intelligence | System & Diagnostics | `/api/dashboard/page/alertcenter` | BOUND | 60 | CONSISTENT | PRESERVED_BY_CONTRACT | LOW | Render page-specific data. |
| dashboardguide | Dashboard User Guide / UAT Checklist | Help & UAT | `/api/dashboard/page/dashboardguide` | BOUND | 72 | CONSISTENT | PRESERVED_BY_CONTRACT | LOW | Render page-specific data. |
| productionreadiness | Production Readiness / Freeze Report | Help & UAT | `/api/dashboard/page/productionreadiness` | BOUND | 478 | CONSISTENT | PRESERVED_BY_CONTRACT | LOW | Render page-specific data. |
| decisiontruth | Decision Truth Journey | Decision & Risk | `/api/dashboard/page/decisiontruth` | BOUND | 3 | CONSISTENT | PRESERVED_BY_CONTRACT | LOW | Render page-specific data. |
| configgovernance | Config Governance & Approval | Admin & Settings | `/api/dashboard/page/configgovernance` | EMPTY_BY_VALID_REASON | 0 | CONSISTENT_DIAGNOSTIC_EMPTY_STATE | PRESERVED_BY_CONTRACT | LOW | Render page-specific empty state with source/filter diagnostics. |
| runtimecontrol | Runtime Control Panel | System & Diagnostics | `/api/dashboard/page/runtimecontrol` | EMPTY_BY_VALID_REASON | 0 | CONSISTENT_DIAGNOSTIC_EMPTY_STATE | PRESERVED_BY_CONTRACT | LOW | Render page-specific empty state with source/filter diagnostics. |
| userrights | User Management & Role Governance | Admin & Settings | `/api/dashboard/page/userrights` | EMPTY_BY_VALID_REASON | 0 | CONSISTENT_DIAGNOSTIC_EMPTY_STATE | PRESERVED_BY_CONTRACT | LOW | Render page-specific empty state with source/filter diagnostics. |
| chart | Live Chart Cockpit | COMMAND | `/api/live-chart` | PARTIAL_WITH_REASON | 0 | CONSISTENT_DIAGNOSTIC_EMPTY_STATE | PRESERVED_BY_SCOPED_OE_LIVE_COCKPIT_CLASSES | KNOWN_ERROR_FIXED | Enable candle logging or connect dashboard to a read-only live snapshot candle store. |