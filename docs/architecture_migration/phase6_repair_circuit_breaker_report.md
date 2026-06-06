# Phase 6 Repair Circuit Breaker Report

Circuit states implemented: CLOSED, OPEN, HALF_OPEN.
Tracked fields: failure count, success count, consecutive failures, last error, opened-at, half-open probe-at, next retry-at, rolling latency, rolling failure rate.
Domains: broker_quote, selected_leg_quote_depth, option_chain_coverage, historical_mtf_backfill, broker_order_truth, dashboard_report_refresh.
