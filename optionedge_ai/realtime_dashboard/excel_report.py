from __future__ import annotations

import io
import json
import zipfile
from datetime import datetime, timezone
from typing import Any, Dict, List, Mapping, Sequence, Tuple
from xml.sax.saxutils import escape


def _clean_sheet_name(name: str) -> str:
    bad = set('[]:*?/\\')
    cleaned = ''.join('_' if ch in bad else ch for ch in str(name or 'Sheet')).strip() or 'Sheet'
    return cleaned[:31]


def _col_name(index: int) -> str:
    index += 1
    out = ''
    while index:
        index, rem = divmod(index - 1, 26)
        out = chr(65 + rem) + out
    return out


def _flatten(value: Any) -> Any:
    if value is None:
        return ''
    if isinstance(value, (str, int, float, bool)):
        return value
    try:
        return json.dumps(value, ensure_ascii=False, default=str)
    except Exception:
        return str(value)


def _normalise_rows(rows: Any, max_rows: int = 5000) -> List[Dict[str, Any]]:
    if rows is None:
        return []
    if isinstance(rows, dict):
        rows = [rows]
    if not isinstance(rows, list):
        rows = [{'value': rows}]
    out: List[Dict[str, Any]] = []
    for row in rows[:max_rows]:
        if isinstance(row, Mapping):
            out.append({str(k): _flatten(v) for k, v in row.items()})
        else:
            out.append({'value': _flatten(row)})
    return out


def _headers(rows: Sequence[Mapping[str, Any]], preferred: Sequence[str] = ()) -> List[str]:
    seen: List[str] = []
    keys = set()
    for p in preferred:
        if p and p not in keys:
            keys.add(p)
            seen.append(p)
    for row in rows:
        for k in row.keys():
            if k not in keys:
                keys.add(k)
                seen.append(str(k))
    return seen or ['message']


class DashboardExcelReportBuilder:
    """Build a professional multi-sheet XLSX report using only stdlib."""

    def __init__(self, title: str = 'OptionEdge_AI Dashboard Report') -> None:
        self.title = title

    def build(self, summary: Dict[str, Any], live_chart: Dict[str, Any] | None, filters: Dict[str, Any]) -> bytes:
        tables = summary.get('tables', {}) if isinstance(summary, dict) else {}
        charts = summary.get('charts', {}) if isinstance(summary, dict) else {}
        kpis = summary.get('kpis', {}) if isinstance(summary, dict) else {}
        status = summary.get('system_status', {}) if isinstance(summary, dict) else {}
        prediction = summary.get('prediction_overview', {}) if isinstance(summary, dict) else {}
        pages = summary.get('dashboard_pages', {}) if isinstance(summary, dict) else {}
        live_chart = live_chart or {}

        overview_rows = [
            {'Metric': 'Report Generated At', 'Value': datetime.now().isoformat(timespec='seconds')},
            {'Metric': 'Start Date', 'Value': filters.get('start') or ''},
            {'Metric': 'End Date', 'Value': filters.get('end') or ''},
            {'Metric': 'Mode', 'Value': filters.get('mode') or 'ALL'},
            {'Metric': 'Instrument', 'Value': filters.get('instrument') or 'ALL'},
            {'Metric': 'Timeframe', 'Value': filters.get('timeframe') or ''},
            {'Metric': 'System Mode', 'Value': status.get('mode', '')},
            {'Metric': 'Market Session', 'Value': status.get('market_session', '')},
            {'Metric': 'Kite Status', 'Value': status.get('kite_status', '')},
            {'Metric': 'Open Trades', 'Value': kpis.get('open_trades', 0)},
            {'Metric': 'Net P&L', 'Value': kpis.get('net_pnl', 0)},
            {'Metric': 'Risk Health %', 'Value': kpis.get('risk_health_score', 0)},
            {'Metric': 'Configured Capital', 'Value': kpis.get('configured_capital', 0)},
            {'Metric': 'Available Capital', 'Value': kpis.get('available_capital', 0)},
            {'Metric': 'Allowed Capital Per Trade', 'Value': kpis.get('allowed_capital_per_trade', 0)},
            {'Metric': 'Capital Rejections', 'Value': kpis.get('capital_rejections', 0)},
            {'Metric': 'Prediction Permission', 'Value': prediction.get('latest_permission', '')},
            {'Metric': 'Prediction Bias', 'Value': prediction.get('latest_bias', '')},
        ]

        sheets: List[Tuple[str, List[Dict[str, Any]], Sequence[str]]] = [
            ('Overview', overview_rows, ['Metric', 'Value']),
            ('Command Center', _normalise_rows(tables.get('daily_activity', [])) + _normalise_rows(tables.get('recent_decisions', []), 300), []),
            ('Market Prediction', _normalise_rows(tables.get('market_predictions', [])) or _normalise_rows(prediction.get('latest', {})), []),
            ('Capital Rejections', _normalise_rows(tables.get('capital_rejections', [])), []),
            ('Capital Events', _normalise_rows(tables.get('capital_events', [])), []),
            ('Portfolio Risk Command', _normalise_rows(tables.get('portfolio_risk', []), 500), ['timestamp','instrument','strategy','status','approved','risk_mode','portfolio_heat','max_portfolio_heat','capital_at_risk','capital_available','net_delta','net_gamma','net_theta','net_vega','same_expiry_concentration_pct','correlated_exposure_pct','gap_risk_1pct','gap_risk_2pct','vol_up_10pct_risk','vol_down_10pct_risk','next_action','reasons','warnings']),
            ('Portfolio Exposure', _normalise_rows(tables.get('portfolio_exposure', []), 1000), ['timestamp','instrument','dimension','key','net_delta','net_gamma','net_theta','net_vega','capital_at_risk','quantity','heat_pct','concentration_pct','risk_status','explanation']),
            ('Portfolio Stress', _normalise_rows(tables.get('portfolio_stress', []), 1000), ['timestamp','instrument','scenario','spot_shock_pct','iv_shock_pct','estimated_pnl','estimated_loss','portfolio_heat_after','status','explanation']),
            ('Lot Size Validation', _normalise_rows(tables.get('lot_size_validation', []), 500) + _normalise_rows(tables.get('symbol_resolution', []), 500) + _normalise_rows(tables.get('instrument_master_freshness', []), 100), ['timestamp','stage','mode','instrument','status','approved','action','approved_lots','requested_lots','lot_size','executable_quantity','leg_count','total_leg_quantity','display_note','reason_code','reason_message']),
            ('Unified Data Truth', _normalise_rows(tables.get('unified_data_truth', []), 500), ['timestamp','truth_id','stage','mode','instrument','decision_id','snapshot_id','option_chain_snapshot_id','global_status','global_score','gate_approved','gate_action','gate_reason','gate_reasons','gate_warnings','source_contract','no_fallback_policy']),
            ('Unified Truth Layers', _normalise_rows(tables.get('unified_truth_layers', []), 1000), ['timestamp','truth_id','stage','instrument','layer','status','approved','score','action','reason','reasons','diagnostics.source','diagnostics.option_chain_status','diagnostics.observed_strike_rows']),
            ('Unified Schema Contract', _normalise_rows(tables.get('unified_schema_contract_truth', []), 1000) + _normalise_rows(tables.get('unified_published_schema_contract_truth', []), 1000), ['timestamp','truth_id','truth_layer','source_category','contract_status','contract_action','contract_score','contract_reason','schema_contract_version','canonical_schema_version','aliases_applied','missing_required_fields','deprecated_fields_seen','strict_field_contract']),
            ('Unified Schema Violations', _normalise_rows(tables.get('unified_schema_contract_violations', []), 1000) + _normalise_rows(tables.get('unified_schema_contract_status', []), 1000), ['timestamp','truth_id','truth_layer','source_category','status','action','reason','contract_status','contract_action','missing_required_fields','unknown_contract_fields','deprecated_fields_seen']),
            ('Unified Identity Correlation', _normalise_rows(tables.get('unified_identity_correlation_truth', []), 1000) + _normalise_rows(tables.get('unified_published_identity_correlation_truth', []), 1000), ['timestamp','truth_id','correlation_id','source_category','identity_status','identity_action','identity_score','identity_reason','identity_fields_present','identity_fields_missing','identity_chain','no_orphan_event_contract','replay_trace_contract']),
            ('Unified Identity Violations', _normalise_rows(tables.get('unified_identity_correlation_violations', []), 1000) + _normalise_rows(tables.get('unified_identity_correlation_status', []), 1000), ['timestamp','truth_id','correlation_id','source_category','status','action','reason','identity_status','identity_action','identity_fields_missing','identity_chain']),
            ('Unified Freshness Latency', _normalise_rows(tables.get('unified_freshness_latency_truth', []), 1000) + _normalise_rows(tables.get('unified_published_freshness_latency_truth', []), 1000), ['timestamp','truth_id','correlation_id','source_category','instrument','status','action','score','reason','freshness_status','freshness_action','freshness_score','freshness_reason','quote_age_ms','candle_age_sec','option_chain_age_sec','broker_position_age_sec','capital_snapshot_age_sec','order_status_age_sec','max_observed_age_ms','freshness_components_checked','freshness_components_stale','freshness_components_missing','no_stale_execution_contract']),
            ('Unified Freshness Violations', _normalise_rows(tables.get('unified_freshness_latency_violations', []), 1000) + _normalise_rows(tables.get('unified_freshness_latency_status', []), 1000), ['timestamp','truth_id','source_category','instrument','status','action','reason','freshness_status','freshness_components_stale','freshness_components_missing','quote_age_ms','option_chain_age_sec','broker_position_age_sec','capital_snapshot_age_sec','order_status_age_sec']),
            ('Unified Idempotency Dedup', _normalise_rows(tables.get('unified_idempotency_dedup_truth', []), 1000) + _normalise_rows(tables.get('unified_published_idempotency_dedup_truth', []), 1000), ['timestamp','truth_id','correlation_id','source_category','instrument','idempotency_key','idempotency_scope','dedupe_status','dedupe_action','dedupe_score','dedupe_reason','seen_count','duplicate_count','dedupe_window_seconds','duplicate_guard_contract','order_submission_lock_contract','same_symbol_open_trade_guard']),
            ('Unified Duplicate Violations', _normalise_rows(tables.get('unified_idempotency_dedup_violations', []), 1000) + _normalise_rows(tables.get('unified_idempotency_dedup_status', []), 1000), ['timestamp','truth_id','source_category','instrument','idempotency_key','idempotency_scope','status','action','reason','dedupe_status','dedupe_action','seen_count','duplicate_count','order_submission_lock_contract','same_symbol_open_trade_guard']),
            ('Unified Transaction Atomicity', _normalise_rows(tables.get('unified_transaction_atomicity_truth', []), 1000) + _normalise_rows(tables.get('unified_published_transaction_atomicity_truth', []), 1000), ['timestamp','truth_id','transaction_id','source_category','instrument','transaction_phase','transaction_status','transaction_action','transaction_score','transaction_reason','transaction_completed_sequence','transaction_missing_sequence','transaction_next_expected_phase','transaction_recovery_required','transaction_partial_failure','transaction_contract']),
            ('Unified Transaction Violations', _normalise_rows(tables.get('unified_transaction_atomicity_violations', []), 1000) + _normalise_rows(tables.get('unified_transaction_atomicity_status', []), 1000), ['timestamp','truth_id','transaction_id','source_category','instrument','transaction_phase','transaction_status','transaction_action','transaction_reason','transaction_completed_sequence','transaction_missing_sequence','transaction_next_expected_phase','transaction_recovery_required','transaction_partial_failure']),
            ('Unified Recovery Restart', _normalise_rows(tables.get('unified_recovery_restart_truth', []), 1000) + _normalise_rows(tables.get('unified_published_recovery_restart_truth', []), 1000), ['timestamp','truth_id','correlation_id','source_category','instrument','recovery_status','recovery_action','recovery_score','recovery_reason','startup_reconciliation_required','broker_reconciled','open_position_count','pending_order_count','unprotected_position_count','orphan_state_count','capital_resync_required','last_truth_snapshot_restored','recovery_checkpoint','recovery_contract']),
            ('Unified Recovery Violations', _normalise_rows(tables.get('unified_recovery_restart_violations', []), 1000) + _normalise_rows(tables.get('unified_recovery_restart_status', []), 1000), ['timestamp','truth_id','source_category','instrument','recovery_status','recovery_action','recovery_reason','startup_reconciliation_required','open_position_count','pending_order_count','unprotected_position_count','orphan_state_count','capital_resync_required','last_truth_snapshot_restored','hard_gate_contract']),
            ('Unified Model Feature', _normalise_rows(tables.get('unified_model_feature_truth', []), 1000) + _normalise_rows(tables.get('unified_published_model_feature_truth', []), 1000), ['timestamp','truth_id','correlation_id','source_category','instrument','model_feature_status','model_feature_action','model_feature_score','model_feature_reason','model_version','model_name','model_family','feature_snapshot_id','feature_set_version','feature_source','feature_count','feature_hash','input_data_quality','prediction_direction','prediction_confidence','prediction_reason','model_staleness','model_age_seconds','model_drift_status','replay_ready','audit_preserved','hard_gate_contract']),
            ('Unified Model Violations', _normalise_rows(tables.get('unified_model_feature_violations', []), 1000) + _normalise_rows(tables.get('unified_model_feature_status', []), 1000), ['timestamp','truth_id','source_category','instrument','model_feature_status','model_feature_action','model_feature_reason','model_version','feature_snapshot_id','input_data_quality','prediction_confidence','prediction_reason','model_staleness','model_drift_status','hard_gate_contract']),
            ('Unified Config Snapshot', _normalise_rows(tables.get('unified_config_snapshot_truth', []), 1000) + _normalise_rows(tables.get('unified_published_config_snapshot_truth', []), 1000), ['timestamp','truth_id','correlation_id','source_category','instrument','config_snapshot_status','config_snapshot_action','config_snapshot_score','config_snapshot_reason','config_snapshot_id','config_snapshot_hash','config_source_path','config_source_hash','active_mode','risk_config_hash','rr_minimum','rr_preferred','rr_reject_below','min_probability_of_profit','capital_limit','max_daily_loss','max_trade_risk_pct','expiry_rules_hash','option_chain_quality_threshold_hash','telegram_policy_hash','kill_switch_status','strategy_flags_hash','strategy_enabled_count','strategy_disabled_count','config_keys_captured','missing_required_config_keys','config_contract']),
            ('Unified Config Violations', _normalise_rows(tables.get('unified_config_snapshot_violations', []), 1000) + _normalise_rows(tables.get('unified_config_snapshot_status', []), 1000), ['timestamp','truth_id','source_category','instrument','config_snapshot_status','config_snapshot_action','config_snapshot_reason','config_snapshot_id','active_mode','missing_required_config_keys','config_keys_captured','config_contract']),
            ('Unified Central Publish', _normalise_rows(tables.get('unified_central_publish_records', []), 1500), ['timestamp','truth_id','truth_layer','source_category','decision_id','trade_id','snapshot_id','instrument','status','action','reason','publish_mode','publish_status','consumer_contract','no_private_data_contract']),
            ('Unified Publish Status', _normalise_rows(tables.get('unified_central_publish_status', []), 500), ['timestamp','truth_id','truth_layer','source_category','status','action','reason','publish_status','consumer_contract','no_private_data_contract']),
            ('Unified Central Read', _normalise_rows(tables.get('unified_central_read_snapshot', []), 100), ['timestamp','truth_id','instrument','read_mode','read_status','read_action','read_reason','selected_layers','missing_critical_layers','central_read_contract','no_private_read_contract','no_silent_fallback_policy']),
            ('Unified Read Layers', _normalise_rows(tables.get('unified_central_read_layers', []), 1500), ['timestamp','truth_id','instrument','layer','truth_layer','status','score','action','reason','central_read_source_category','central_read_status','central_read_contract','no_private_read_contract']),
            ('Unified Read Contract', _normalise_rows(tables.get('unified_central_read_status', []), 100) + _normalise_rows(tables.get('unified_central_read_contract', []), 100), ['timestamp','truth_id','instrument','status','read_status','read_action','read_reason','contract','decision_contract','dashboard_contract','report_contract','paper_live_scope']),
            ('Unified Hard Enforcement', _normalise_rows(tables.get('unified_truth_hard_enforcement', []), 300) + _normalise_rows(tables.get('unified_hard_enforcement_status', []), 300), ['timestamp','truth_id','instrument','stage','mode','enabled','approved','status','action','reason','score','required_layers','blocked_layers','warning_layers','missing_layers','gate_reasons','no_silent_fallback_policy']),
            ('Unified Hard Layers', _normalise_rows(tables.get('unified_truth_hard_enforcement_layers', []), 1500), ['timestamp','truth_id','instrument','stage','truth_layer','required','source_status','source_action','source_reason','source_score','enforcement_status','enforcement_action','enforcement_reason','hard_enforcement_mode','no_silent_fallback_policy']),
            ('Unified Execution Blocks', _normalise_rows(tables.get('unified_truth_execution_block', []), 300), ['timestamp','truth_id','instrument','status','no_execution_reason','rejection_stage','rejection_severity','reason','unified_truth_score','blocked_layers','warning_layers','missing_layers']),
            ('Unified Time Clock', _normalise_rows(tables.get('unified_time_clock_truth', []), 500) + _normalise_rows(tables.get('unified_published_time_clock_truth', []), 500), ['timestamp','truth_id','instrument','status','score','action','reason','diagnostics.time_authority','diagnostics.timestamp_utc','diagnostics.timestamp_local','diagnostics.exchange_timezone','diagnostics.business_date','diagnostics.market_session_state','diagnostics.clock_drift_ms','diagnostics.event_age_ms','diagnostics.drift_status','diagnostics.freshness_status','time_authority','unified_timestamp_utc','unified_timestamp_local','clock_drift_status','freshness_status']),
            ('Unified Instrument Master', _normalise_rows(tables.get('unified_instrument_master_truth', []), 500), ['timestamp','truth_id','instrument','status','score','action','reason','diagnostics.instrument_resolver','diagnostics.selected_symbol','diagnostics.leg_count','diagnostics.tradingsymbols','diagnostics.instrument_tokens','diagnostics.lot_sizes','diagnostics.expiry']),
            ('Unified Market Session', _normalise_rows(tables.get('unified_market_session_truth', []), 500), ['timestamp','truth_id','instrument','status','score','action','reason','diagnostics.market_session','diagnostics.expiry_day','diagnostics.holiday_status','diagnostics.special_session']),
            ('Unified Candle MTF', _normalise_rows(tables.get('unified_candle_mtf_truth', []), 500), ['timestamp','truth_id','instrument','status','score','action','reason','diagnostics.candle_source','diagnostics.latest_candle_time','diagnostics.timeframes','diagnostics.mtf_alignment','diagnostics.chart_direction','diagnostics.chart_score','diagnostics.missing_candle_policy']),
            ('Unified Market Data', _normalise_rows(tables.get('unified_market_data_truth', []), 500), ['timestamp','truth_id','instrument','status','score','action','reason','diagnostics.spot_price','diagnostics.chart_direction','diagnostics.chart_score','diagnostics.source']),
            ('Unified Option Chain', _normalise_rows(tables.get('unified_option_chain_truth', []), 500), ['timestamp','truth_id','instrument','status','score','action','reason','diagnostics.option_chain_status','diagnostics.observed_strike_rows','diagnostics.pcr','diagnostics.max_pain','diagnostics.atm_iv','diagnostics.iv_percentile','diagnostics.source']),
            ('Unified Strategy Signal', _normalise_rows(tables.get('unified_strategy_signal_truth', []), 500), ['timestamp','truth_id','instrument','status','score','action','reason','diagnostics.strategy','diagnostics.signal','diagnostics.timeframe','diagnostics.pattern','diagnostics.confidence','diagnostics.invalidation_reason','diagnostics.selected_option_legs']),
            ('Unified AI Prediction', _normalise_rows(tables.get('unified_ai_prediction_truth', []), 500), ['timestamp','truth_id','instrument','status','score','action','reason','diagnostics.prediction_direction','diagnostics.prediction_score','diagnostics.model_version','diagnostics.feature_snapshot_id','diagnostics.prediction_reason','diagnostics.input_quality']),
            ('Unified Model Feature Layer', _normalise_rows(tables.get('unified_model_feature_truth', []), 500) + _normalise_rows(tables.get('unified_published_model_feature_truth', []), 500), ['timestamp','truth_id','instrument','model_feature_status','model_feature_score','model_feature_action','model_feature_reason','model_version','feature_snapshot_id','feature_set_version','input_data_quality','prediction_confidence','prediction_reason','model_staleness','model_drift_status','replay_ready','audit_preserved']),
            ('Unified Config Snapshot Layer', _normalise_rows(tables.get('unified_config_snapshot_truth', []), 500) + _normalise_rows(tables.get('unified_published_config_snapshot_truth', []), 500), ['timestamp','truth_id','instrument','config_snapshot_status','config_snapshot_score','config_snapshot_action','config_snapshot_reason','config_snapshot_id','config_snapshot_hash','active_mode','rr_minimum','rr_preferred','capital_limit','max_daily_loss','kill_switch_status','strategy_enabled_count','strategy_disabled_count']),
            ('Unified Manual Override', _normalise_rows(tables.get('unified_manual_override_truth', []), 500) + _normalise_rows(tables.get('unified_published_manual_override_truth', []), 500), ['timestamp','truth_id','correlation_id','source_category','instrument','manual_override_status','manual_override_action','manual_override_score','manual_override_reason','manual_override_id','override_detected','override_type','override_action','override_actor','override_channel','override_time','override_reason','affected_trade_id','affected_decision_id','affected_order_id','affected_broker_order_id','affected_position_id','before_state','after_state','approval_state','mobile_confirmation_state','kill_switch_state','mode_before','mode_after','manual_override_contract','hard_gate_contract']),
            ('Unified Manual Override Violations', _normalise_rows(tables.get('unified_manual_override_violations', []), 500) + _normalise_rows(tables.get('unified_manual_override_status', []), 500), ['timestamp','truth_id','source_category','instrument','manual_override_status','manual_override_action','manual_override_reason','manual_override_id','override_type','override_action','override_actor','override_reason','before_state','after_state','hard_gate_contract']),
            ('Unified Broker Position', _normalise_rows(tables.get('unified_position_broker_truth', []), 500), ['timestamp','truth_id','instrument','status','score','action','reason']),
            ('Unified Capital Risk', _normalise_rows(tables.get('unified_capital_risk_truth', []), 500), ['timestamp','truth_id','instrument','status','score','action','reason','diagnostics.available_capital','diagnostics.capital_used','diagnostics.portfolio_heat','diagnostics.daily_pnl']),
            ('Unified Lifecycle', _normalise_rows(tables.get('unified_trade_lifecycle_truth', []), 500) + _normalise_rows(tables.get('unified_execution_lifecycle_truth', []), 500), ['timestamp','truth_id','instrument','status','score','action','reason','diagnostics.selected_strategy','diagnostics.decision_status','diagnostics.protection_status']),
            ('Unified PnL Truth', _normalise_rows(tables.get('unified_pnl_truth', []), 500), ['timestamp','truth_id','instrument','status','score','action','reason','diagnostics.net_pnl','diagnostics.realized_pnl','diagnostics.unrealized_pnl','diagnostics.mtm_source','diagnostics.pnl_reliability']),
            ('Unified Explanation', _normalise_rows(tables.get('unified_decision_explanation_truth', []), 500), ['timestamp','truth_id','instrument','status','score','action','reason','diagnostics.primary_reject_reason','diagnostics.secondary_reject_reasons','diagnostics.rejection_stage','diagnostics.human_explanation','diagnostics.reasons','diagnostics.final_score']),
            ('Unified Alerts', _normalise_rows(tables.get('unified_alert_event_truth', []), 500), ['timestamp','truth_id','instrument','status','score','action','reason']),
            ('Unified Config Runtime', _normalise_rows(tables.get('unified_config_runtime_truth', []), 500), ['timestamp','truth_id','instrument','status','score','action','reason','diagnostics.mode','diagnostics.fail_closed','diagnostics.min_score','diagnostics.require_option_chain_for_options','diagnostics.require_data_truth_for_execution','diagnostics.config_snapshot_contract']),
            ('Unified Audit Replay', _normalise_rows(tables.get('unified_audit_replay_truth', []), 500), ['timestamp','truth_id','instrument','status','score','action','reason','diagnostics.decision_id','diagnostics.market_snapshot_id','diagnostics.option_chain_snapshot_id','diagnostics.snapshot_id','diagnostics.schema_version']),
            ('Unified Private Audit Summary', _normalise_rows(tables.get('unified_private_data_audit_summary', []), 100) + _normalise_rows(tables.get('unified_truth_audit_status', []), 100), ['timestamp','audit_id','status','scanned_files','findings','high_findings','medium_findings','low_findings','top_modules','top_layers','action','reason','read_only']),
            ('Unified Private Audit Findings', _normalise_rows(tables.get('unified_private_data_audit_findings', []), 1500), ['timestamp','audit_id','severity','suspected_layer','finding_type','module_path','line_number','code_excerpt','reason','recommendation','read_only','action_taken']),
            ('Unified Legacy Fallback Removal', _normalise_rows(tables.get('unified_legacy_fallback_removal_status', []), 100), ['timestamp','mode','status','action','reason','disabled_rows','central_required_layers','no_silent_fallback_policy','fake_dummy_data','dynamic_data_only']),
            ('Unified Disabled Fallbacks', _normalise_rows(tables.get('unified_legacy_fallback_disabled_rows', []), 1500), ['timestamp','category','truth_id','truth_layer','instrument','status','action','reason','source','no_silent_fallback_policy','fake_dummy_data','dynamic_data_only']),
            ('Data Truth Gate', _normalise_rows(tables.get('data_truth', []), 500), ['timestamp','stage','instrument','strategy','status','approved','action','data_truth_score','reliability','reason','reasons','warnings']),
            ('Data Truth Legs', _normalise_rows(tables.get('data_truth_legs', []), 1000), ['timestamp','stage','instrument','tradingsymbol','exchange','instrument_token','expiry','strike','option_type','transaction','quantity','lot_size','ltp','bid','ask','bid_qty','ask_qty','depth_available','quote_age_seconds','quality_score','status','reasons']),
            ('Vol Intelligence', _normalise_rows(tables.get('volatility_intelligence', []), 500), ['timestamp','instrument','status','vol_risk','vol_regime','volatility_score','atm_iv','iv_rank','iv_percentile','realized_vol','implied_realized_spread','expected_move_pct','expected_move_low','expected_move_high','put_skew','call_skew','term_structure_state','vol_crush_probability','strategy_recommendation','primary_reason','warnings']),
            ('Option Chain Pro', _normalise_rows(tables.get('option_chain_intelligence', []), 1000), ['timestamp','instrument','expiry','strike','moneyness','call_oi','call_oi_change_pct','call_ltp','call_tradingsymbol','put_ltp','put_oi','put_oi_change_pct','put_tradingsymbol','call_source','put_source']),
            ('Option Greeks Heat', _normalise_rows(tables.get('option_chain_greeks', []), 1000), ['timestamp','instrument','expiry','strike','moneyness','call_gamma','call_vega','call_theta','call_delta','call_iv','call_ltp','put_ltp','put_iv','put_delta','put_theta','put_vega','put_gamma']),
            ('Option Market Mood AI', _normalise_rows(tables.get('option_market_mood', []), 200) + _normalise_rows(tables.get('option_decision_watchlist', []), 200), ['timestamp','instrument','market_mood','direction_bias','oi_interpretation','greeks_interpretation','support_zone','resistance_zone','premium_risk','expiry_risk','suggested_strategy','action','confidence_score','simple_explanation','decision_phase','paper_live_scope','suggested_gate_future','excel_export','next_action']),
            ('Option Strike Insights', _normalise_rows(tables.get('option_strike_insights', []), 1000), ['instrument','expiry','strike','zone','data_quality','call_ltp','put_ltp','call_oi','put_oi','call_oi_change_pct','put_oi_change_pct','iv_call_put','delta_call_put','theta_call_put','vega_call_put','gamma_call_put','max_pain_relation','simple_interpretation','risk_snapshot','next_action']),
            ('Option Data Quality', _normalise_rows(tables.get('option_data_quality', []), 500), ['timestamp','instrument','data_status','observed_strike_rows','source','reason']),
            ('Vol Surface', _normalise_rows(tables.get('volatility_surface', []), 500), ['timestamp','instrument','expiry','spot','dte_days','atm_strike','atm_iv','put_skew_5pct','call_skew_5pct','rr_25_delta','butterfly_25_delta','skew_slope','expected_move_low','expected_move_high','quality_score','points_used','liquid_points','warnings']),
            ('Vol Skew Term', _normalise_rows(tables.get('volatility_skew', []), 500) + _normalise_rows(tables.get('volatility_term_structure', []), 500), []),
            ('Quant Scenario EV', _normalise_rows(tables.get('quant_scenario', []), 500), ['timestamp','instrument','strategy','status','approved','probability_of_profit','expected_value','expected_r','cost_adjusted_rr','probability_of_max_loss','probability_of_50pct_loss','probability_of_target_hit','probability_of_stop_hit','p5_payoff','p50_payoff','p95_payoff','tail_risk_score','distribution_quality','theta_decay_adjusted_ev','iv_crush_adjusted_ev','slippage_adjusted_ev','bid_ask_cost_adjusted_ev','same_day_theta_dominance','primary_reason','reasons','warnings']),
            ('Scenario Payoff Matrix', _normalise_rows(tables.get('scenario_payoff', []), 1000), ['timestamp','instrument','strategy','spot','weight','payoff']),
            ('Smart Execution', _normalise_rows(tables.get('smart_execution', []), 500), ['timestamp','instrument','strategy','status','approved','execution_style','order_type','fair_spread_price','expected_fill_price','expected_slippage_pct','fill_probability','impact_cost_pct','quality_score','retry_budget','slice_count','reason','reasons']),
            ('Execution Quality', _normalise_rows(tables.get('execution_quality', []), 500), ['timestamp','instrument','strategy','status','execution_style','expected_fill_price','actual_fill_price','slippage_pct','fill_quality_score','retry_count','partial_fill_status','leg_repair_status','order_ids','notes']),
            ('Live Chart Candles', _normalise_rows(live_chart.get('candles', [])), []),
            ('Live Chart Decisions', _normalise_rows(live_chart.get('decision_explanation', {})) + _normalise_rows(live_chart.get('trade_lifecycle', [])), []),
            ('Open Positions', _normalise_rows(tables.get('open_positions', [])), []),
            ('Trades', _normalise_rows(tables.get('recent_trades', [])), []),
            ('Trade Legs', _normalise_rows(tables.get('recent_trade_legs', [])), []),
            ('Executions', _normalise_rows(tables.get('recent_executions', [])), []),
            ('Rejections', _normalise_rows(tables.get('recent_rejections', [])), []),
            ('Risk Controls', _normalise_rows(tables.get('recent_risk_controls', [])) + _normalise_rows(summary.get('readiness_checks', [])), []),
            ('Alerts', _normalise_rows(tables.get('recent_alerts', [])), []),
            ('Telegram Delivery', _normalise_rows(tables.get('telegram_delivery', [])), []),
            ('Scanner Events', _normalise_rows(tables.get('recent_scanner_events', [])), []),
            ('Indicator Signals', _normalise_rows(tables.get('recent_indicator_signals', [])), []),
            ('Decision Fusion', _normalise_rows(tables.get('recent_decision_fusion', [])), []),
            ('Backtesting', _normalise_rows(tables.get('recent_backtests', [])), []),
            ('Charts Summary', _normalise_rows({k: v for k, v in charts.items() if isinstance(v, (str, int, float, bool))}), []),
            ('Why Trade No Trade', _normalise_rows(pages.get('why_trade', {}).get('summary', [])) + _normalise_rows(pages.get('why_trade', {}).get('recent_decisions', []), 300), []),
            ('Trade Approval Queue', _normalise_rows(pages.get('approval_queue', {}).get('pending', [])), []),
            ('Small Capital Mode', _normalise_rows(pages.get('small_capital', {}).get('summary', [])) + _normalise_rows(pages.get('small_capital', {}).get('blocked_strategies', []), 300), []),
            ('Market Mood Day Type', _normalise_rows(pages.get('market_mood', {}).get('summary', [])) + _normalise_rows(pages.get('market_mood', {}).get('chart_events', []), 300), []),
            ('Best Setup Now', _normalise_rows(pages.get('best_setup', {}).get('summary', [])) + _normalise_rows(pages.get('best_setup', {}).get('candidates', []), 300), []),
            ('Position Control Center', _normalise_rows(pages.get('position_control', {}).get('positions', [])) + _normalise_rows(pages.get('position_control', {}).get('lifecycle', []), 300), ['trade_id','instrument','strategy','pnl_state','entry_spread_value','current_spread_value','spread_loss_pct_from_entry','current_pnl','price_status','pnl_reliability','protection_status','next_action','what_to_do_now']),
            ('Exit Intelligence', _normalise_rows(pages.get('exit_intelligence', {}).get('summary', [])) + _normalise_rows(pages.get('exit_intelligence', {}).get('partial_exits', []), 300), []),
            ('Missed Opportunity', _normalise_rows(pages.get('missed_opportunity', {}).get('summary', [])) + _normalise_rows(pages.get('missed_opportunity', {}).get('rejections', []), 300), []),
            ('Daily PnL Risk Report', _normalise_rows(pages.get('daily_risk', {}).get('summary', [])) + _normalise_rows(pages.get('daily_risk', {}).get('readiness_checks', []), 300), ['trades_taken','open_positions','closed_trades','closed_booked_net_pnl','open_unrealized_pnl','display_note','net_pnl','capital_protection','next_trade_allowed']),
            ('Strategy Performance Pro', _normalise_rows(pages.get('strategy_performance', {}).get('summary', [])) + _normalise_rows(pages.get('strategy_performance', {}).get('closed_trades', []), 300), []),
            ('Backtest Replay Pro', _normalise_rows(pages.get('backtest_replay_pro', {}).get('summary', [])) + _normalise_rows(pages.get('backtest_replay_pro', {}).get('reports', []), 300), []),
            ('Telegram Control Center', _normalise_rows(pages.get('telegram_control', {}).get('summary', [])) + _normalise_rows(pages.get('telegram_control', {}).get('delivery', []), 300), []),
            ('Smart Execution Page', _normalise_rows(pages.get('smart_execution', {}).get('summary', [])) + _normalise_rows(pages.get('smart_execution', {}).get('decisions', []), 300) + _normalise_rows(pages.get('smart_execution', {}).get('quality', []), 300), []),
            ('Broker Truth 2.0', _normalise_rows(pages.get('broker_truth_v2', {}).get('summary', [])) + _normalise_rows(pages.get('broker_truth_v2', {}).get('records', []), 300) + _normalise_rows(pages.get('broker_truth_v2', {}).get('diffs', []), 500), []),
            ('Controlled LIVE Truth', _normalise_rows(tables.get('controlled_live', []), 500) + _normalise_rows(tables.get('restricted_live_dry_run', []), 300), ['timestamp','instrument','strategy','controlled_live_status','manual_approval_status','manual_approval_expiry','restricted_dry_run_status','broker_truth_status','order_preview_status','protection_preview_status','controlled_live_block_codes','real_order_placement_status','final_execution_router_decision']),
            ('Controlled LIVE Orders', _normalise_rows(tables.get('controlled_live_order_preview', []), 500), ['timestamp','instrument','strategy','exchange','tradingsymbol','transaction_type','quantity','product','order_type','price','tag','real_order_placement']),
            ('Controlled LIVE State Events', _normalise_rows(tables.get('controlled_live_state_events', []), 500), ['timestamp','decision_id','strategy','symbol','state','reason','evidence']),
            ('Small Capital Intelligence', _normalise_rows(pages.get('small_capital_intelligence', {}).get('summary', [])) + _normalise_rows(pages.get('small_capital_intelligence', {}).get('records', []), 300) + _normalise_rows(pages.get('small_capital_intelligence', {}).get('capital_events', []), 300), []),
            ('Strategy Factory 2.0', _normalise_rows(pages.get('strategy_factory', {}).get('summary', [])) + _normalise_rows(pages.get('strategy_factory', {}).get('decisions', []), 400) + _normalise_rows(pages.get('strategy_factory', {}).get('rules', []), 100), []),
            ('Edge Proof 2.0', _normalise_rows(pages.get('research_validation', {}).get('summary', [])) + _normalise_rows(pages.get('research_validation', {}).get('approval', []), 500) + _normalise_rows(tables.get('research_validation', []), 500), ['timestamp','instrument','strategy','setup_key','regime','approval_status','action','approved_for_live','approved_for_paper','confidence_score','sample_size','expectancy_r','slippage_adjusted_expectancy_r','win_rate','profit_factor','walk_forward_status','oos_status','edge_decay_status','reason_code','plain_english_summary','next_action']),
            ('Walk Forward OOS Proof', _normalise_rows(pages.get('research_validation', {}).get('walk_forward', []), 500) + _normalise_rows(pages.get('research_validation', {}).get('out_of_sample', []), 500), []),
            ('Edge Decay Review', _normalise_rows(pages.get('research_validation', {}).get('edge_decay', []), 500) + _normalise_rows(pages.get('research_validation', {}).get('false_positive', []), 500) + _normalise_rows(pages.get('research_validation', {}).get('missed_trade', []), 500), []),
            ('Compliance Governance', _normalise_rows(pages.get('compliance_governance', {}).get('summary', [])) + _normalise_rows(pages.get('compliance_governance', {}).get('audit', []), 500), ['timestamp','instrument','mode','stage','status','approved','strategy','strategy_id','algo_id','order_tag','config_version','model_version','decision_snapshot_hash','input_market_data_hash','risk_approval_id','broker_order_id','reason_for_entry','reason_for_exit','human_override','compliance_status','plain_english_summary','next_action']),
            ('Self Governance', _normalise_rows(pages.get('self_governance', {}).get('summary', [])) + _normalise_rows(pages.get('self_governance', {}).get('records', []), 500), ['timestamp','instrument','configured_mode','system_mode','trade_permission','status','approved','action','size_multiplier','strategy_scope','system_health_score','reason','plain_english_summary','next_action']),
            ('Self Governance Signals', _normalise_rows(pages.get('self_governance', {}).get('signals', []), 500), ['timestamp','instrument','system_mode','name','severity','value','threshold','reason','action','source']),
            ('Decision Snapshots', _normalise_rows(pages.get('compliance_governance', {}).get('decision_snapshots', []), 500), []),
            ('Order Tags Audit', _normalise_rows(pages.get('compliance_governance', {}).get('order_tags', []), 500) + _normalise_rows(pages.get('compliance_governance', {}).get('compliance', []), 500), []),
            ('AI Shadow Intelligence', _normalise_rows(pages.get('ai_shadow_intelligence', {}).get('summary', [])) + _normalise_rows(pages.get('ai_shadow_intelligence', {}).get('records', []), 500), ['timestamp','instrument','strategy','authority','status','recommended_action','confidence','regime_probability','breakout_probability','range_probability','premium_decay_risk','slippage_risk','false_breakout_probability','entry_quality','exit_urgency','drift_status','reason']),
            ('AI Feature Store', _normalise_rows(pages.get('ai_shadow_intelligence', {}).get('features', []), 500), []),
            ('Portfolio Risk Page', _normalise_rows(pages.get('portfolio_risk_command', {}).get('summary', [])) + _normalise_rows(pages.get('portfolio_risk_command', {}).get('records', []), 300) + _normalise_rows(pages.get('portfolio_risk_command', {}).get('exposures', []), 500) + _normalise_rows(pages.get('portfolio_risk_command', {}).get('stress', []), 500), []),
            ('Zone OI Flow', _normalise_rows(pages.get('zone_oi_flow_intelligence', {}).get('summary', [])) + _normalise_rows(pages.get('zone_oi_flow_intelligence', {}).get('zone_rows', []), 500) + _normalise_rows(pages.get('zone_oi_flow_intelligence', {}).get('oi_flow_rows', []), 500) + _normalise_rows(pages.get('zone_oi_flow_intelligence', {}).get('confluence_rows', []), 200) + _normalise_rows(pages.get('zone_oi_flow_intelligence', {}).get('replay_rows', []), 500) + _normalise_rows(pages.get('zone_oi_flow_intelligence', {}).get('decision_impact_rows', []), 200) + _normalise_rows(pages.get('zone_oi_flow_intelligence', {}).get('acceptance_rows', []), 200) + _normalise_rows(pages.get('zone_oi_flow_intelligence', {}).get('uat_readiness_rows', []), 100) + _normalise_rows(pages.get('zone_oi_flow_intelligence', {}).get('field_contract_rows', []), 100), []),
            ('Telegram Chart Snapshots', _normalise_rows(pages.get('telegram_chart_snapshots', {}).get('summary', [])) + _normalise_rows(pages.get('telegram_chart_snapshots', {}).get('records', []), 200), []),

            ('Simple Trader View', _normalise_rows(pages.get('simple_trader_view', {}).get('summary', [])) + _normalise_rows(pages.get('simple_trader_view', {}).get('recent_decisions', []), 100), []),
            ('Data Reliability', _normalise_rows(pages.get('data_reliability', {}).get('summary', [])) + _normalise_rows(pages.get('data_reliability', {}).get('events', []), 500) + _normalise_rows(pages.get('data_reliability', {}).get('websocket', []), 200) + _normalise_rows(pages.get('data_reliability', {}).get('broker_desync', []), 200), []),
            ('Real Option Replay', _normalise_rows(pages.get('real_option_replay', {}).get('summary', [])) + _normalise_rows(pages.get('real_option_replay', {}).get('liquidity', []), 500), []),
            ('Live Execution Hardening', _normalise_rows(pages.get('live_execution_hardening', {}).get('summary', [])) + _normalise_rows(pages.get('live_execution_hardening', {}).get('checks', []), 200), []),
            ('Trade Lifecycle', _normalise_rows(pages.get('trade_lifecycle_intelligence', {}).get('summary', []), 500), []),
            ('Controlled Learning', _normalise_rows(pages.get('controlled_learning', {}).get('summary', [])) + _normalise_rows(pages.get('controlled_learning', {}).get('history', []), 300), []),
            ('Strategy Quality Ranking', _normalise_rows(pages.get('strategy_quality_ranking', {}).get('ranking', [])) + _normalise_rows({'best_strategy_today': pages.get('strategy_quality_ranking', {}).get('best_strategy_today',''), 'avoid_strategy_today': pages.get('strategy_quality_ranking', {}).get('avoid_strategy_today',''), 'best_instrument': pages.get('strategy_quality_ranking', {}).get('best_instrument','')}), []),
            ('Telegram Daily Report', _normalise_rows(pages.get('telegram_daily_report', {}).get('summary', [])) + _normalise_rows(pages.get('telegram_daily_report', {}).get('delivery', []), 300), []),
            ('Production Health', _normalise_rows(pages.get('production_health', {}).get('summary', [])) + _normalise_rows(pages.get('production_health', {}).get('feature_flags', [])), []),

            ('Live Market Scanner', _normalise_rows(pages.get('live_market_scanner', {}).get('summary', [])) + _normalise_rows(pages.get('live_market_scanner', {}).get('opportunities', []), 500), []),
            ('Scanner Library', _normalise_rows(pages.get('prebuilt_scanner_library', {}).get('templates', []), 500), []),
            ('Custom Scanner Builder', _normalise_rows(pages.get('custom_scanner_builder', {}).get('rules', []), 500) + _normalise_rows(pages.get('custom_scanner_builder', {}).get('latest_fact_sheet', [])), []),
            ('Technical Summary', _normalise_rows(pages.get('technical_summary', {}).get('summary', [])) + _normalise_rows(pages.get('technical_summary', {}).get('chart_events', []), 300), []),
            ('Strategy Discovery', _normalise_rows(pages.get('strategy_discovery', {}).get('best', []), 200) + _normalise_rows(pages.get('strategy_discovery', {}).get('avoid', []), 200) + _normalise_rows(pages.get('strategy_discovery', {}).get('all', []), 300), []),
            ('Strategy Builder', _normalise_rows(pages.get('strategy_builder_backtest', {}).get('builder', [])) + _normalise_rows(pages.get('strategy_builder_backtest', {}).get('results', []), 300), []),
            ('Virtual Deployment', _normalise_rows(pages.get('virtual_deployment', {}).get('deployments', []), 300), []),
            ('Telegram Actionable', _normalise_rows(pages.get('telegram_actionable_execution', {}).get('preview', []), 100), []),
            ('Backtest Result Table', _normalise_rows(pages.get('backtest_result_table', {}).get('results', []), 300), []),
            ('Scanner Trade Workflow', _normalise_rows(pages.get('scanner_to_trade_workflow', {}).get('workflow', []), 100), []),
            ('Institutional Safety', _normalise_rows(pages.get('dashboard_context_v2', {}).get('summary', [])) + _normalise_rows(pages.get('no_trade_intelligence', {}).get('summary', [])) + _normalise_rows(pages.get('kill_switch_command_center', {}).get('summary', [])), []),
            ('Strategy Edge Validation', _normalise_rows(pages.get('strategy_edge_validation', {}).get('summary', [])) + _normalise_rows(pages.get('strategy_edge_validation', {}).get('matrix', []), 500) + _normalise_rows(tables.get('decision_intelligence', []), 300), []),
            ('Pre Trade Data Gate', _normalise_rows(pages.get('pre_trade_data_quality_gate', {}).get('summary', [])) + _normalise_rows(pages.get('pre_trade_data_quality_gate', {}).get('checks', []), 300), []),
            ('Broker Reconciliation v2', _normalise_rows(pages.get('broker_reconciliation_v2', {}).get('summary', [])) + _normalise_rows(pages.get('broker_reconciliation_v2', {}).get('diffs', []), 300) + _normalise_rows(tables.get('broker_reconciliation_hard_gate', []), 300), []),
            ('Option Execution Realism', _normalise_rows(pages.get('realistic_option_execution', {}).get('summary', [])) + _normalise_rows(pages.get('realistic_option_execution', {}).get('checks', []), 300) + _normalise_rows(pages.get('realistic_option_execution', {}).get('simulated_fills', []), 300), []),
            ('Loss Prevention', _normalise_rows(pages.get('loss_prevention_intelligence', {}).get('summary', [])) + _normalise_rows(pages.get('loss_prevention_intelligence', {}).get('checks', []), 300), []),
            ('Telegram Advanced', _normalise_rows(pages.get('telegram_advanced_approval', {}).get('preview', []), 100), []),
            ('Learning Review', _normalise_rows(pages.get('post_session_learning_review', {}).get('summary', [])) + _normalise_rows(pages.get('post_session_learning_review', {}).get('suggestions', []), 300), []),
            ('Portfolio Heat Capital', _normalise_rows(pages.get('portfolio_heat_exposure', {}).get('summary', [])) + _normalise_rows(pages.get('capital_growth_planner', {}).get('summary', [])), []),
            ('Regime Edge Matrix', _normalise_rows(pages.get('strategy_edge_validation', {}).get('regime_matrix', []), 500), []),
            ('Order Lifecycle', _normalise_rows(pages.get('order_lifecycle_state_machine', {}).get('summary', [])) + _normalise_rows(pages.get('order_lifecycle_state_machine', {}).get('orders', []), 500), []),
            ('Premium Path', _normalise_rows(pages.get('realistic_option_execution', {}).get('premium_path', [])), []),
            ('Event Risk Calendar', _normalise_rows(pages.get('event_expiry_risk', {}).get('summary', [])) + _normalise_rows(pages.get('event_expiry_risk', {}).get('events', []), 300), []),
            ('Learning Proposals', _normalise_rows(pages.get('post_session_learning_review', {}).get('proposals', []), 300), []),
            ('Muted Setups', _normalise_rows(pages.get('loss_prevention_intelligence', {}).get('muted_setups', []), 300), []),
            ('Dashboard Commands', _normalise_rows(pages.get('kill_switch_command_center', {}).get('recent_commands', []), 300), []),
            ('Chart Snapshot', _normalise_rows(pages.get('chart_snapshot', {}).get('summary', [])), []),

        ]
        return self._xlsx_bytes(sheets)

    def _xlsx_bytes(self, sheets: List[Tuple[str, List[Dict[str, Any]], Sequence[str]]]) -> bytes:
        safe_names: List[str] = []
        used: Dict[str, int] = {}
        for name, _, _ in sheets:
            base = _clean_sheet_name(name)
            n = used.get(base, 0)
            used[base] = n + 1
            safe_names.append(base if n == 0 else _clean_sheet_name(f'{base}_{n+1}'))

        out = io.BytesIO()
        with zipfile.ZipFile(out, 'w', compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr('[Content_Types].xml', self._content_types(len(sheets)))
            z.writestr('_rels/.rels', self._root_rels())
            z.writestr('xl/workbook.xml', self._workbook_xml(safe_names))
            z.writestr('xl/_rels/workbook.xml.rels', self._workbook_rels(len(sheets)))
            z.writestr('xl/styles.xml', self._styles_xml())
            for idx, ((_, rows, preferred), safe_name) in enumerate(zip(sheets, safe_names), start=1):
                z.writestr(f'xl/worksheets/sheet{idx}.xml', self._worksheet_xml(safe_name, rows, preferred))
            z.writestr('docProps/core.xml', self._core_xml())
            z.writestr('docProps/app.xml', self._app_xml(len(sheets)))
        return out.getvalue()

    def _worksheet_xml(self, sheet_name: str, rows: List[Dict[str, Any]], preferred: Sequence[str]) -> str:
        rows = rows or [{'message': 'No records found for selected filters.'}]
        headers = _headers(rows, preferred)
        max_col = max(1, len(headers))
        last_col = _col_name(max_col - 1)
        xml_rows = []
        xml_rows.append(f'<row r="1"><c r="A1" s="1" t="inlineStr"><is><t>{escape(self.title)}</t></is></c></row>')
        xml_rows.append(f'<row r="2"><c r="A2" s="2" t="inlineStr"><is><t>{escape(sheet_name)}</t></is></c></row>')
        xml_rows.append('<row r="3"/>')
        xml_rows.append('<row r="4">' + ''.join(self._cell(4, c, h, style=3) for c, h in enumerate(headers)) + '</row>')
        for ridx, row in enumerate(rows, start=5):
            xml_rows.append(f'<row r="{ridx}">' + ''.join(self._cell(ridx, c, row.get(h, '')) for c, h in enumerate(headers)) + '</row>')
        row_count = max(5, len(rows) + 4)
        dims = f'A1:{last_col}{row_count}'
        widths = ''.join(f'<col min="{i}" max="{i}" width="{18 if i < 8 else 28}" customWidth="1"/>' for i in range(1, max_col + 1))
        auto_filter = f'<autoFilter ref="A4:{last_col}{row_count}"/>'
        return f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <dimension ref="{dims}"/>
  <sheetViews><sheetView workbookViewId="0"><pane ySplit="4" topLeftCell="A5" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>
  <cols>{widths}</cols>
  <sheetData>{''.join(xml_rows)}</sheetData>
  {auto_filter}
  <pageMargins left="0.7" right="0.7" top="0.75" bottom="0.75" header="0.3" footer="0.3"/>
</worksheet>'''

    def _cell(self, row_idx: int, col_idx: int, value: Any, style: int = 0) -> str:
        ref = f'{_col_name(col_idx)}{row_idx}'
        value = _flatten(value)
        if isinstance(value, bool):
            return f'<c r="{ref}" s="{style}" t="b"><v>{1 if value else 0}</v></c>'
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return f'<c r="{ref}" s="{style}"><v>{value}</v></c>'
        text = escape(str(value))
        return f'<c r="{ref}" s="{style}" t="inlineStr"><is><t>{text}</t></is></c>'

    def _content_types(self, count: int) -> str:
        sheets = ''.join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for i in range(1, count + 1))
        return f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/><Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/><Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>{sheets}</Types>'''

    def _root_rels(self) -> str:
        return '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/><Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/></Relationships>'''

    def _workbook_xml(self, names: Sequence[str]) -> str:
        sheets = ''.join(f'<sheet name="{escape(name)}" sheetId="{i}" r:id="rId{i}"/>' for i, name in enumerate(names, start=1))
        return f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><workbookPr date1904="false"/><sheets>{sheets}</sheets></workbook>'''

    def _workbook_rels(self, count: int) -> str:
        rels = ''.join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1, count + 1))
        rels += f'<Relationship Id="rId{count + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        return f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{rels}</Relationships>'''

    def _styles_xml(self) -> str:
        return '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <fonts count="4"><font><sz val="10"/><name val="Calibri"/></font><font><b/><sz val="15"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font><font><i/><sz val="10"/><color rgb="FF667085"/><name val="Calibri"/></font><font><b/><sz val="10"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font></fonts>
  <fills count="4"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FF0B1F35"/><bgColor indexed="64"/></patternFill></fill><fill><patternFill patternType="solid"><fgColor rgb="FF0B5FFF"/><bgColor indexed="64"/></patternFill></fill></fills>
  <borders count="2"><border><left/><right/><top/><bottom/><diagonal/></border><border><left style="thin"><color rgb="FFD9E7F6"/></left><right style="thin"><color rgb="FFD9E7F6"/></right><top style="thin"><color rgb="FFD9E7F6"/></top><bottom style="thin"><color rgb="FFD9E7F6"/></bottom><diagonal/></border></borders>
  <cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
  <cellXfs count="4"><xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1"/><xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyFill="1" applyFont="1"/><xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1"/><xf numFmtId="0" fontId="3" fillId="3" borderId="1" xfId="0" applyFill="1" applyFont="1" applyBorder="1"/></cellXfs>
  <cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
</styleSheet>'''

    def _core_xml(self) -> str:
        now = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')
        return f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?><cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:dcmitype="http://purl.org/dc/dcmitype/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><dc:title>{escape(self.title)}</dc:title><dc:creator>OptionEdge_AI</dc:creator><cp:lastModifiedBy>OptionEdge_AI</cp:lastModifiedBy><dcterms:created xsi:type="dcterms:W3CDTF">{now}</dcterms:created><dcterms:modified xsi:type="dcterms:W3CDTF">{now}</dcterms:modified></cp:coreProperties>'''

    def _app_xml(self, count: int) -> str:
        return f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties" xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes"><Application>OptionEdge_AI</Application><DocSecurity>0</DocSecurity><ScaleCrop>false</ScaleCrop><HeadingPairs><vt:vector size="2" baseType="variant"><vt:variant><vt:lpstr>Worksheets</vt:lpstr></vt:variant><vt:variant><vt:i4>{count}</vt:i4></vt:variant></vt:vector></HeadingPairs></Properties>'''
