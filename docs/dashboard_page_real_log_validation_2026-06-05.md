# Dashboard Page Real-Log Validation - 2026-06-05

- date: 2026-06-05
- instrument: NIFTY
- mode: PAPER
- registered_page_count: 86
- status_counts: {'STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED': 63, 'DATA_AVAILABLE': 11, 'NO_SOURCE_FILES': 2, 'NO_ROWS': 10}
- failed_pages: []
- unsafe_pages: []

| page_id | status | data_status | rows_read | rows_returned | files_read | missing_required_categories | optional_missing_categories | safety |
|---|---|---|---:|---:|---:|---|---|---|
| aishadow | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| alertcenter | OK | DATA_AVAILABLE | 285 | 192 | 4 | data_quality_events, data_truth, executions, observability_events, risk_controls, runtime_bindings, runtime_control |  | OK |
| approvalqueue | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| backtestautopsy | OK | DATA_AVAILABLE | 186 | 93 | 1 | backtest_reports, backtest_truth, loss_attribution, trade_candidates, trade_failure_analysis |  | OK |
| backtestpro | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| backtestreplaytrust | OK | NO_SOURCE_FILES | 0 | 0 | 0 | backtest_replay_pro, backtest_reports, backtest_source_data, backtest_truth, chronomarket_vault_manifest, cmv_replay_manifest, datewise_backtest, loss_attribution, option_premium_candles, option_premium_replay, option_premium_rows, option_replay_reports, option_replay_source_data |  | OK |
| backtestresults | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| bestsetup | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| brokertruth | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| callputwriting | OK | NO_ROWS | 0 | 0 | 0 | market_prediction, oi_flow_intelligence, option_chain, option_chain_snapshot, option_quotes, technical_summary, unified_candle_mtf_truth, unified_option_chain_truth, unified_published_candle_mtf_truth, unified_published_option_chain_truth, zone_intelligence, zone_oi_flow_intelligence, zone_oi_flow_replay |  | OK |
| capital | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| chart | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| command | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| commandcockpit | OK | DATA_AVAILABLE | 659 | 380 | 7 | backtest_reports, capital_events, decision_latency, executions, exit_orders, market_prediction, observability_events, partial_exit, prediction_outcomes, prediction_risk, risk_controls, strategy_decision_truth, trade_candidates |  | OK |
| compliancegovernance | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| configgovernance | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| context | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| customscanner | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| dailyrisk | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| dashboardguide | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| datareliability | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| datatruthgate | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| datebacktest | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| decision | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| decisiontruth | OK | DATA_AVAILABLE | 372 | 186 | 2 | backtest_truth, data_truth, data_truth_legs, decision_latency, loss_attribution, strategy_decision_truth, trade_candidates |  | OK |
| executiontruth | OK | DATA_AVAILABLE | 6 | 6 | 2 | broker_reconciliation, broker_truth, broker_truth_diffs, controlled_live, controlled_live_status, executions, trade_lifecycle |  | OK |
| exitintel | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| institutionalsafety | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| learningcontrol | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| lifecycleintel | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| livehardening | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| livemarketscanner | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| marketmood | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| missedopportunity | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| optionchainpro | OK | NO_SOURCE_FILES | 0 | 0 | 0 | broker_option_chain, data_truth, data_truth_legs, kite_option_chain, kite_quotes, live_option_chain, live_option_chain_summary, option_chain, option_chain_snapshot, option_chain_snapshots, option_chain_ticks, option_quote_snapshot, option_quotes, unified_option_chain_truth, unified_published_option_chain_truth |  | OK |
| optionmarketmood | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| optionreplay | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| papermarketvalidation | OK | DATA_AVAILABLE | 742 | 370 | 4 |  | data_quality_events, data_truth, data_truth_legs, decision_latency, executions, exit_orders, loss_attribution, observability_events, partial_exit, strategy_decision_truth, trade_candidates, trade_failure_analysis | OK |
| performance | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| positioncontrol | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| positionrisk | OK | NO_ROWS | 0 | 0 | 0 | capital_events, executions, exit_orders, partial_exit, portfolio_exposure, portfolio_risk, portfolio_stress, position_supervisor, risk_controls, strike_selection |  | OK |
| positions | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| prediction | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| productionhealth | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| productionreadiness | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| professionallatency | OK | DATA_AVAILABLE | 835 | 556 | 4 |  | decision_latency, observability_events | OK |
| quantscenario | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| reports | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| researchvalidation | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| risk | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| runtimecontrol | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| scannerlibrary | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| scannerworkflow | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| selfgovernance | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| setupwatch | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| simpleview | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| smallcapital | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| smallcapitalpro | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| smartexecution | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| strategybuilder | OK | DATA_AVAILABLE | 744 | 372 | 5 | backtest_reports, capital_events, data_truth, data_truth_legs, decision_latency, live_option_chain_summary, market_prediction, observability_events, option_chain, option_chain_snapshot, option_quote_snapshot, option_quotes, risk_controls, scanner_events, strategy_builder_backtest, strategy_decision_truth, strike_selection, trade_candidates |  | OK |
| strategydiscovery | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| strategyfactory | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| strategypro | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| strategyranking | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| strategyscenario | OK | DATA_AVAILABLE | 372 | 186 | 2 | option_chain, option_quotes, quant_scenario, scenario_payoff, strategy_decision_truth, strategy_factory, trade_candidates |  | OK |
| strikeinsights | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| technicalsummary | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| telegramaction | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| telegramcontrol | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| telegramdaily | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| telegramsnapshots | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| tradereviewjournal | OK | DATA_AVAILABLE | 372 | 186 | 2 | executions, loss_attribution, strategy_decision_truth, trade_candidates, trade_failure_analysis, trade_lifecycle |  | OK |
| tradingwarroom | OK | DATA_AVAILABLE | 378 | 192 | 4 | data_truth, data_truth_legs, decision_fusion, executions, indicator_signals, kite_quotes, live_option_chain_summary, market_prediction, observability_events, option_quote_snapshot, option_quotes, risk_controls, scanner_events, strategy_decision_truth, strike_selection, trade_candidates |  | OK |
| traporderflow | OK | NO_ROWS | 0 | 0 | 0 | market_prediction, oi_flow_intelligence, option_chain, option_chain_snapshot, option_quotes, technical_summary, unified_candle_mtf_truth, unified_option_chain_truth, unified_published_candle_mtf_truth, unified_published_option_chain_truth, zone_intelligence, zone_oi_flow_intelligence, zone_oi_flow_replay |  | OK |
| unifiedtruth | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| userrights | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| virtualdeployment | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| volatilityintel | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| whytrade | OK | STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED | 0 | 0 | 0 |  |  | OK |
| zoneoidatatruth | OK | NO_ROWS | 0 | 0 | 0 | market_prediction, oi_flow_intelligence, option_chain, option_chain_snapshot, option_quotes, technical_summary, unified_candle_mtf_truth, unified_option_chain_truth, unified_published_candle_mtf_truth, unified_published_option_chain_truth, zone_intelligence, zone_oi_flow_intelligence, zone_oi_flow_replay |  | OK |
| zoneoidecision | OK | NO_ROWS | 0 | 0 | 0 | market_prediction, oi_flow_intelligence, option_chain, option_chain_snapshot, option_quotes, technical_summary, unified_candle_mtf_truth, unified_option_chain_truth, unified_published_candle_mtf_truth, unified_published_option_chain_truth, zone_intelligence, zone_oi_flow_intelligence, zone_oi_flow_replay |  | OK |
| zoneoiexitimpact | OK | NO_ROWS | 0 | 0 | 0 | market_prediction, oi_flow_intelligence, option_chain, option_chain_snapshot, option_quotes, technical_summary, unified_candle_mtf_truth, unified_option_chain_truth, unified_published_candle_mtf_truth, unified_published_option_chain_truth, zone_intelligence, zone_oi_flow_intelligence, zone_oi_flow_replay |  | OK |
| zoneoiflow | OK | NO_ROWS | 0 | 0 | 0 | market_prediction, oi_flow_intelligence, option_chain, option_chain_snapshot, option_quotes, technical_summary, unified_candle_mtf_truth, unified_option_chain_truth, unified_published_candle_mtf_truth, unified_published_option_chain_truth, zone_intelligence, zone_oi_flow_intelligence, zone_oi_flow_replay |  | OK |
| zoneoioverview | OK | NO_ROWS | 0 | 0 | 0 | market_prediction, oi_flow_intelligence, option_chain, option_chain_snapshot, option_quotes, technical_summary, unified_candle_mtf_truth, unified_option_chain_truth, unified_published_candle_mtf_truth, unified_published_option_chain_truth, zone_intelligence, zone_oi_flow_intelligence, zone_oi_flow_replay |  | OK |
| zoneoireplay | OK | NO_ROWS | 0 | 0 | 0 | market_prediction, oi_flow_intelligence, option_chain, option_chain_snapshot, option_quotes, technical_summary, unified_candle_mtf_truth, unified_option_chain_truth, unified_published_candle_mtf_truth, unified_published_option_chain_truth, zone_intelligence, zone_oi_flow_intelligence, zone_oi_flow_replay |  | OK |
| zoneoiriskgov | OK | NO_ROWS | 0 | 0 | 0 | market_prediction, oi_flow_intelligence, option_chain, option_chain_snapshot, option_quotes, technical_summary, unified_candle_mtf_truth, unified_option_chain_truth, unified_published_candle_mtf_truth, unified_published_option_chain_truth, zone_intelligence, zone_oi_flow_intelligence, zone_oi_flow_replay |  | OK |
