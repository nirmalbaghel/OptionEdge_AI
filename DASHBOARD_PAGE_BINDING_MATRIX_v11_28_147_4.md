# DASHBOARD PAGE BINDING MATRIX v11_28_147_4

This matrix documents data-source and empty-state contracts for every discovered dashboard page.

| page_id | required/fallback source | empty-state rule | filter behavior | evidence |
|---|---|---|---|---|
| tradingwarroom | dashboard_pages.tradingwarroom | No published data rows for trading_war_room; page must render diagnostic empty state. | FILTER_AWARE | page-health row_count=0 |
| backtestautopsy | dashboard_pages.backtestautopsy | No published data rows for backtest_trade_autopsy; page must render diagnostic empty state. | FILTER_AWARE | page-health row_count=0 |
| commandcockpit | dashboard_pages.commandcockpit | Renderable data available | FILTER_AWARE | page-health row_count=29 |
| executiontruth | dashboard_pages.executiontruth | Renderable data available | FILTER_AWARE | page-health row_count=3 |
| positionrisk | dashboard_pages.positionrisk | Renderable data available | FILTER_AWARE | page-health row_count=7 |
| optionchainpro | dashboard_pages.optionchainpro | Renderable data available | FILTER_AWARE | page-health row_count=2 |
| zoneoiflow | dashboard_pages.zoneoiflow | Renderable data available | FILTER_AWARE | page-health row_count=29 |
| zoneoioverview | dashboard_pages.zoneoioverview | Renderable data available | FILTER_AWARE | page-health row_count=29 |
| zoneoidecision | dashboard_pages.zoneoidecision | Renderable data available | FILTER_AWARE | page-health row_count=29 |
| callputwriting | dashboard_pages.callputwriting | Renderable data available | FILTER_AWARE | page-health row_count=29 |
| traporderflow | dashboard_pages.traporderflow | Renderable data available | FILTER_AWARE | page-health row_count=29 |
| zoneoiexitimpact | dashboard_pages.zoneoiexitimpact | Renderable data available | FILTER_AWARE | page-health row_count=29 |
| zoneoiriskgov | dashboard_pages.zoneoiriskgov | Renderable data available | FILTER_AWARE | page-health row_count=29 |
| zoneoireplay | dashboard_pages.zoneoireplay | Renderable data available | FILTER_AWARE | page-health row_count=29 |
| zoneoidatatruth | dashboard_pages.zoneoidatatruth | Renderable data available | FILTER_AWARE | page-health row_count=29 |
| strategyscenario | dashboard_pages.strategyscenario | Renderable data available | FILTER_AWARE | page-health row_count=3 |
| backtestreplaytrust | dashboard_pages.backtestreplaytrust | Renderable data available | FILTER_AWARE | page-health row_count=12 |
| tradereviewjournal | dashboard_pages.tradereviewjournal | Renderable data available | FILTER_AWARE | page-health row_count=21 |
| alertcenter | dashboard_pages.alertcenter | Renderable data available | FILTER_AWARE | page-health row_count=60 |
| dashboardguide | dashboard_pages.dashboardguide | Renderable data available | FILTER_AWARE | page-health row_count=72 |
| productionreadiness | dashboard_pages.productionreadiness | Renderable data available | GLOBAL_PAGE | page-health row_count=478 |
| decisiontruth | dashboard_pages.decisiontruth | Renderable data available | FILTER_AWARE | page-health row_count=3 |
| configgovernance | dashboard_pages.configgovernance | No published data rows for config_governance; page must render diagnostic empty state. | GLOBAL_PAGE | page-health row_count=0 |
| runtimecontrol | dashboard_pages.runtimecontrol | No published data rows for runtime_control; page must render diagnostic empty state. | GLOBAL_PAGE | page-health row_count=0 |
| userrights | dashboard_pages.userrights | No published data rows for user_rights; page must render diagnostic empty state. | GLOBAL_PAGE | page-health row_count=0 |
| chart | dashboard_pages contract or /api/live-chart | No candle data: no OHLC candle rows found for selected instrument/timeframe. | FILTER_AWARE | page-health row_count=0 |