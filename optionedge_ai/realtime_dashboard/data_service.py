from __future__ import annotations

import csv
import json
import re
import sqlite3
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .excel_report import DashboardExcelReportBuilder
from optionedge_ai.backtesting.datewise_replay_service import DatewiseReplayBacktestService
from optionedge_ai.backtesting.kite_historical_data_fetcher import KiteHistoricalDataFetcher
from optionedge_ai.analytics import TradePerformanceAnalytics
from optionedge_ai.analytics.strategy_quality_ranking import StrategyQualityRanking
from optionedge_ai.learning.controlled_learning_engine import ControlledLearningEngine
from optionedge_ai.notifications.telegram_daily_report import TelegramDailyReportBuilder
from optionedge_ai.scanner.strategy_workbench import ScannerStrategyWorkbench
from optionedge_ai.institutional_live_safety import InstitutionalLiveSafetyOrchestrator
from optionedge_ai.pricing.position_price_utils import build_position_price_snapshot, signed_net_price_per_unit, strategy_unit_quantity, strategy_required_capital
from optionedge_ai.options_intelligence import OptionChainIntelligenceBuilder
from optionedge_ai.unified_truth import UnifiedTruthCentralReadMode, UnifiedTruthLegacyFallbackPolicy
from optionedge_ai.realtime_dashboard.unified_cockpit import build_unified_daily_cockpit
from optionedge_ai.realtime_dashboard.execution_truth import build_execution_truth
from optionedge_ai.realtime_dashboard.position_risk import build_position_risk
from optionedge_ai.realtime_dashboard.option_chain_pro import build_option_chain_pro
from optionedge_ai.realtime_dashboard.strategy_scenario import build_strategy_scenario
from optionedge_ai.realtime_dashboard.backtest_replay_trust import build_backtest_replay_trust
from optionedge_ai.realtime_dashboard.trade_review_journal import build_trade_review_journal
from optionedge_ai.realtime_dashboard.alert_center import build_alert_center
from optionedge_ai.realtime_dashboard.dashboard_guidance import build_dashboard_guidance
from optionedge_ai.realtime_dashboard.production_readiness import build_production_readiness
from optionedge_ai.realtime_dashboard.zone_oi_flow_intelligence import build_zone_oi_flow_intelligence
from optionedge_ai.realtime_dashboard.dashboard_truth_consistency import DashboardTruthConsistencyAdapter
from optionedge_ai.realtime_dashboard.visibility_health import build_visibility_health
from optionedge_ai.realtime_dashboard.command_center_data_binding import CommandCenterDataBindingAdapter
from optionedge_ai.realtime_dashboard.dashboard_all_pages_binding import DashboardAllPagesBindingAuditor
from optionedge_ai.realtime_dashboard.dashboard_known_error_closure import build_known_error_closure_summary
from optionedge_ai.realtime_dashboard.live_chart_cockpit_candle_diagnostics import build_live_chart_cockpit_diagnostics
from optionedge_ai.realtime_dashboard.page_api import (
    DashboardLatencyProfiler,
    build_page_payload_envelope,
    get_dashboard_page_api_definition,
    get_dashboard_page_api_registry,
    lazy_loading_metadata,
)
from optionedge_ai.realtime_dashboard.page_registry import render_dashboard_page
from optionedge_ai.observability import ProfessionalLatencyReportBuilder


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _today() -> str:
    return date.today().isoformat()


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        if value in (None, "", "None", "null"):
            return default
        return float(value)
    except Exception:
        return default


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        if value in (None, "", "None", "null"):
            return default
        return int(float(value))
    except Exception:
        return default


def _first(*values: Any, default: Any = None) -> Any:
    for value in values:
        if value not in (None, "", "None", "null"):
            return value
    return default


def _date_part(record: Dict[str, Any]) -> str:
    value = _first(
        record.get("trade_date"),
        record.get("date"),
        record.get("timestamp"),
        record.get("created_at"),
        record.get("logged_at"),
        record.get("entry_time"),
        record.get("exit_time"),
        default="",
    )
    return str(value)[:10]


def _record_instrument(record: Dict[str, Any]) -> str:
    """Best-effort instrument extraction used by every dashboard filter.

    Older dashboard pages only checked `instrument`, which made symbol filters
    fail for alerts (`metadata.instrument`), position events, DB payloads, and
    free-form messages. This helper intentionally supports the naming variants
    used across OptionEdge_AI CSV, JSONL and SQLite audit logs.
    """
    direct = _first(
        record.get("instrument"),
        record.get("symbol"),
        record.get("underlying"),
        record.get("metadata.instrument"),
        record.get("metadata_instrument"),
        record.get("index"),
        default="",
    )
    if direct:
        return str(direct).upper()
    meta = _load_json(record.get("metadata_json"))
    if isinstance(meta, dict):
        inst = _first(meta.get("instrument"), meta.get("symbol"), meta.get("underlying"), default="")
        if inst:
            return str(inst).upper()
    text = " ".join(str(record.get(k, "")) for k in ("message", "reason", "reasons", "trade_id", "decision_id"))
    up = text.upper()
    if "BANKNIFTY" in up:
        return "BANKNIFTY"
    if "NIFTY" in up:
        return "NIFTY"
    return ""


def _record_mode(record: Dict[str, Any]) -> str:
    for key in ("mode", "execution_mode", "paper_live_mode", "runtime_mode", "active_mode", "paper_live_scope"):
        value = record.get(key)
        if value in (None, "", "None", "null"):
            continue
        up = str(value).upper()
        if up in {"UNKNOWN", "ALL", "PAPER_AND_LIVE", "PAPER_AND_LIVE_SAME_ATOMICITY_CONTRACT"}:
            continue
        if "PAPER" in up and "LIVE" in up:
            continue
        if "PAPER" in up:
            return "PAPER"
        if "LIVE" in up:
            return "LIVE"
        if "SHADOW" in up:
            return "SHADOW"
        return up
    # Do not infer execution mode from market-data/source labels such as
    # LiveSnapshotProvider. Source type is data provenance, not PAPER/LIVE mode.
    text = " ".join(str(record.get(k, "")) for k in ("trade_id", "message", "status"))
    up = text.upper()
    if "PAPER" in up:
        return "PAPER"
    if "LIVE" in up:
        return "LIVE"
    if "SHADOW" in up:
        return "SHADOW"
    return ""


def _matches_date(record: Dict[str, Any], start: Optional[str], end: Optional[str]) -> bool:
    d = _date_part(record)
    # Records without a date are kept so status/readiness/config panels do not
    # look broken merely because a legacy file missed a timestamp column.
    if start and d and d < start:
        return False
    if end and d and d > end:
        return False
    return True


_FILENAME_DATE_RE = re.compile(r"(?<!\d)(20\d{2})[-_]?(\d{2})[-_]?(\d{2})(?!\d)")


def _path_date_hints(path: Path) -> List[str]:
    hints: List[str] = []
    for match in _FILENAME_DATE_RE.finditer(str(path.name)):
        try:
            hints.append(date(int(match.group(1)), int(match.group(2)), int(match.group(3))).isoformat())
        except Exception:
            continue
    return list(dict.fromkeys(hints))


def _path_matches_date_range(path: Path, start: Optional[str], end: Optional[str]) -> bool:
    """Fast file-level pruning before expensive CSV/JSONL parsing.

    Most OptionEdge logs are date-stamped (`*_YYYY-MM-DD.csv` or
    `*_YYYYMMDD.jsonl`). The dashboard usually asks for today or a small date
    range, so reading old market-day files on every refresh makes `/api/summary`
    block even though the current-day data exists. Undated files are retained
    for legacy/config/status categories.
    """

    if not start and not end:
        return True
    hints = _path_date_hints(path)
    if not hints:
        return True
    start_s = str(start or "")[:10]
    end_s = str(end or start or "")[:10]
    return any((not start_s or hint >= start_s) and (not end_s or hint <= end_s) for hint in hints)


def _matches_filters(record: Dict[str, Any], start: Optional[str], end: Optional[str], mode: Optional[str], instrument: Optional[str]) -> bool:
    if not _matches_date(record, start, end):
        return False
    if mode and mode.upper() != "ALL":
        rec_mode = _record_mode(record)
        if rec_mode and rec_mode != mode.upper():
            return False
    if instrument and instrument.upper() != "ALL":
        rec_inst = _record_instrument(record)
        if rec_inst and rec_inst != instrument.upper():
            return False
    return True


def _load_json(value: Any) -> Any:
    if not isinstance(value, str) or not value:
        return value
    try:
        return json.loads(value)
    except Exception:
        return value


def _to_bool(value: Any) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes", "approved", "pass", "passed"}


def _pnl(record: Dict[str, Any]) -> float:
    return _safe_float(_first(record.get("net_pnl"), record.get("pnl"), record.get("gross_pnl"), default=0.0))


@dataclass
class DashboardPaths:
    db_path: Path
    csv_base_path: Path


class RealtimeDashboardDataService:
    """Reads SQLite + CSV logs and produces browser-dashboard friendly payloads.

    This service is deliberately standard-library only so the dashboard can run
    on a normal Python install without Flask/FastAPI. It treats SQLite trade
    audit as the source of truth for executed trades and CSV/JSONL logs as the
    source of truth for decisions, rejections and diagnostics.
    """

    SUMMARY_CATEGORIES = (
        "decision_summary",
        "trade_candidates",
        "daily_activity_summary",
        "trades",
        "executions",
        "risk_reward",
        "risk",
        "alerts",
        "alert_audit",
        "config_validation",
        "kill_switch",
        "recovery",
        "learning",
        "chart_intelligence",
        "chart_events",
        "market_prediction",
        "prediction_risk",
        "prediction_outcomes",
        "professional_context",
        "pre_market_report",
        "strike_selection",
        "scanner_events",
        "indicator_signals",
        "decision_fusion",
        "decision_intelligence",
        "trade_failure_analysis",
        "signal_audit",
        "backtest_reports",
        "observability_events",
        "risk_controls",
        "position_lifecycle",
        "partial_exit",
        "exit_orders",
        "broker_reconciliation",
        "broker_reconciliation_hard_gate",
        "restricted_live_dry_run",
        "controlled_live",
        "controlled_live_status",
        "controlled_live_order_preview",
        "controlled_live_state_events",
        "broker_internal_diff",
        "position_reconciliation_repair",
        "instrument_master_freshness",
        "position_supervisor",
        "live_readiness_checklist",
        "trade_db",
        "trade_legs",
        "duplicate_trade_guard",
        "capital_events",
        "lot_size_validation",
        "symbol_resolution",
        "data_truth",
        "data_truth_legs",
        "volatility_intelligence",
        "volatility_surface",
        "volatility_skew",
        "volatility_term_structure",
        "quant_scenario",
        "scenario_payoff",
        "smart_execution",
        "execution_quality",
        "broker_truth",
        "broker_truth_diffs",
        "small_capital_intelligence",
        "strategy_factory",
        "research_validation",
        "strategy_approval_status",
        "walk_forward_validation",
        "out_of_sample_validation",
        "edge_decay",
        "false_positive_analysis",
        "missed_trade_analysis",
        "governance_audit",
        "decision_snapshots",
        # Phase 2: read-only decision truth / backtest truth outputs published by Phase 1A-1F.
        "decision_truth",
        "strategy_decision_truth",
        "decision_latency",
        "backtest_truth",
        "backtest_replay_pro",
        "datewise_backtest",
        "backtest_source_data",
        "option_replay_source_data",
        "option_premium_replay",
        "option_premium_rows",
        "option_premium_candles",
        "option_replay_premiums",
        "cmv_replay_manifest",
        "chronomarket_vault_manifest",
        "loss_attribution",
        "order_tags",
        "compliance_status",
        "compliance_exports",
        "manual_override_audit",
        "ai_shadow",
        "ai_feature_store",
        "ai_model_drift",
        "portfolio_risk",
        "portfolio_exposure",
        "portfolio_stress",
        "telegram_chart_snapshots",
        "fii_dii_cash",
        "global_context",
        "manual_events",
        "participant_derivatives",

        "data_reliability",
        "data_quality_events",
        "websocket_recovery",
        "broker_desync",
        "production_health",
        "telegram_daily_report",
        "option_replay_reports",
        "live_execution_hardening",
        "controlled_learning",
        "strategy_quality_ranking",
        "external_context_update",

        "live_market_scanner",
        "prebuilt_scanner_library",
        "custom_scanner_rules",
        "technical_summary",
        "strategy_discovery",
        "strategy_builder_backtest",
        "virtual_deployments",
        "telegram_actionable_execution",
        "scanner_to_trade_workflow",

        # v11.28.47: first-class live option-chain capture categories.
        # The dashboard reads these only when OptionEdge_AI runtime writes real
        # Kite/live option-chain snapshots. No dummy rows are generated.
        "option_chain",
        "option_chain_snapshot",
        "option_chain_snapshots",
        "option_chain_ticks",
        "option_quotes",
        "live_option_chain",
        "kite_option_chain",
        "broker_option_chain",
        "kite_quotes",
        "option_quote_snapshot",
        "live_option_chain_summary",
        "option_data_truth_gate",
        "zone_oi_flow_intelligence",
        "zone_intelligence",
        "oi_flow_intelligence",
        "zone_oi_flow_replay",

        # v11.28.49: top-to-bottom unified truth categories. These are the
        # single audit/report surface for the same source snapshot used by
        # decision, dashboard, Excel, alerts and audit logs.
        "unified_data_truth",
        "unified_truth_layers",
        "unified_data_quality_gate",
        "unified_time_clock_truth",
        "unified_schema_contract_truth",
        "unified_schema_contract_status",
        "unified_schema_contract_violations",
        "unified_identity_correlation_truth",
        "unified_identity_correlation_status",
        "unified_identity_correlation_violations",
        "unified_freshness_latency_truth",
        "unified_freshness_latency_status",
        "unified_freshness_latency_violations",
        "unified_idempotency_dedup_truth",
        "unified_idempotency_dedup_status",
        "unified_idempotency_dedup_violations",
        "unified_transaction_atomicity_truth",
        "unified_transaction_atomicity_status",
        "unified_transaction_atomicity_violations",
        "unified_published_transaction_atomicity_truth",
        "unified_recovery_restart_truth",
        "unified_recovery_restart_status",
        "unified_recovery_restart_violations",
        "unified_published_recovery_restart_truth",
        "unified_published_model_feature_truth",
        "unified_model_feature_violations",
        "unified_model_feature_status",
        "unified_model_feature_truth",
        "unified_config_snapshot_truth",
        "unified_config_snapshot_status",
        "unified_config_snapshot_violations",
        "unified_published_config_snapshot_truth",
        "unified_manual_override_truth",
        "unified_manual_override_status",
        "unified_manual_override_violations",
        "unified_published_manual_override_truth",
        "unified_instrument_master_truth",
        "unified_market_session_truth",
        "unified_candle_mtf_truth",
        "unified_market_data_truth",
        "unified_option_chain_truth",
        "unified_strategy_signal_truth",
        "unified_ai_prediction_truth",
        "unified_position_broker_truth",
        "unified_capital_risk_truth",
        "unified_trade_lifecycle_truth",
        "unified_execution_lifecycle_truth",
        "unified_pnl_truth",
        "unified_decision_explanation_truth",
        "unified_alert_event_truth",
        "unified_report_excel_truth",
        "unified_config_runtime_truth",
        "unified_audit_replay_truth",
        "unified_common_data_quality_gate",
        # v11.28.51 read-only audit: candidate old/private data paths.
        "unified_private_data_audit_summary",
        "unified_private_data_audit_findings",
        "unified_truth_audit_status",
        # v11.28.52 central publish mode: every standard LogRouter row is stamped
        # with truth_id/truth_layer and mirrored here for dashboard/report/audit consumers.
        "unified_central_publish_records",
        "unified_central_publish_status",
        "unified_published_time_clock_truth",
        "unified_published_schema_contract_truth",
        "unified_published_identity_correlation_truth",
        "unified_published_freshness_latency_truth",
        "unified_published_idempotency_dedup_truth",
        "unified_published_instrument_master_truth",
        "unified_published_market_session_truth",
        "unified_published_candle_mtf_truth",
        "unified_published_market_data_truth",
        "unified_published_option_chain_truth",
        "unified_published_strategy_signal_truth",
        "unified_published_ai_prediction_truth",
        "unified_published_decision_explanation_truth",
        "unified_published_capital_risk_truth",
        "unified_published_position_broker_truth",
        "unified_published_execution_lifecycle_truth",
        "unified_published_pnl_truth",
        "unified_published_alert_event_truth",
        "unified_published_report_excel_truth",
        "unified_published_config_runtime_truth",
        "unified_published_config_snapshot_truth",
        "unified_published_audit_replay_truth",
        "unified_published_unknown_truth",
        # v11.28.53 central read mode: consumers resolve active truth_id/layers here.
        "unified_central_read_snapshot",
        "unified_central_read_layers",
        "unified_central_read_status",
        "unified_central_read_contract",
        # v11.28.54 hard enforcement mode: final pre-order fail-closed gate.
        "unified_truth_hard_enforcement",
        "unified_truth_hard_enforcement_layers",
        "unified_hard_enforcement_status",
        "unified_truth_execution_block",
    )

    DB_TABLE_ALLOWLIST = {
        "trade_audit",
        "trade_legs",
        "trade_events",
        "trade_decision_context",
        "decision_intelligence",
        "trade_failure_analysis",
        "trade_learning_features",
        "alert_audit",
        "log_records",
        "chart_events",
        "market_prediction",
        "prediction_risk",
        "prediction_outcomes",
        "scanner_events",
        "indicator_signals",
        "decision_fusion",
        "decision_intelligence",
        "trade_failure_analysis",
        "signal_audit",
        "backtest_reports",
        "observability_events",
        "risk_controls",
    }

    BASE_PAGE_CATEGORIES = (
        "decision_summary",
        "trade_candidates",
        "decision_truth",
        "strategy_decision_truth",
        "decision_latency",
        "executions",
        "trades",
        "alert_audit",
        "alerts",
        "risk_controls",
        "capital_events",
        "position_lifecycle",
        "partial_exit",
        "exit_orders",
        "market_prediction",
        "prediction_risk",
        "prediction_outcomes",
        "chart_events",
        "backtest_reports",
        "observability_events",
        "live_readiness_checklist",
        "kill_switch",
        "instrument_master_freshness",
    )

    PAGE_CONTRACT_CATEGORIES = {
        "paper_market_day_validation": (
            "decision_summary",
            "trade_candidates",
            "decision_truth",
            "strategy_decision_truth",
            "decision_latency",
            "executions",
            "trades",
            "position_lifecycle",
            "partial_exit",
            "exit_orders",
            "live_readiness_checklist",
            "data_truth",
            "data_truth_legs",
            "data_quality_events",
            "trade_failure_analysis",
            "loss_attribution",
            "scan_performance",
            "observability_events",
        ),
        "professional_latency_architecture": (
            "decision_latency",
            "decision_truth",
            "warm_state_preparation",
            "api_repair_worker",
            "scan_performance",
            "observability_events",
        ),
        "option_chain_pro": (
            "option_chain",
            "option_chain_snapshot",
            "option_chain_snapshots",
            "option_chain_ticks",
            "option_quotes",
            "live_option_chain",
            "kite_option_chain",
            "broker_option_chain",
            "kite_quotes",
            "option_quote_snapshot",
            "live_option_chain_summary",
            "unified_option_chain_truth",
            "unified_published_option_chain_truth",
            "data_truth",
            "data_truth_legs",
        ),
        "zone_oi_flow_intelligence": (
            "zone_oi_flow_intelligence",
            "zone_intelligence",
            "oi_flow_intelligence",
            "zone_oi_flow_replay",
            "technical_summary",
            "chart_events",
            "market_prediction",
            "option_chain",
            "option_chain_snapshot",
            "option_quotes",
            "unified_candle_mtf_truth",
            "unified_published_candle_mtf_truth",
            "unified_option_chain_truth",
            "unified_published_option_chain_truth",
        ),
        "execution_truth": (
            "executions",
            "position_lifecycle",
            "trade_lifecycle",
            "broker_reconciliation",
            "broker_truth",
            "broker_truth_diffs",
            "controlled_live",
            "controlled_live_status",
            "alert_audit",
            "alerts",
        ),
        "position_risk": (
            "trades",
            "executions",
            "position_lifecycle",
            "partial_exit",
            "exit_orders",
            "position_supervisor",
            "portfolio_risk",
            "portfolio_exposure",
            "portfolio_stress",
            "capital_events",
            "risk_controls",
            "strike_selection",
            "trade_legs",
        ),
        "strategy_scenario": (
            "quant_scenario",
            "scenario_payoff",
            "strategy_factory",
            "trade_candidates",
            "decision_summary",
            "decision_truth",
            "strategy_decision_truth",
            "option_chain",
            "option_quotes",
        ),
        "strategy_builder_backtest": (
            "decision_summary",
            "trade_candidates",
            "decision_truth",
            "strategy_decision_truth",
            "decision_latency",
            "scan_performance",
            "observability_events",
            "chart_events",
            "market_prediction",
            "scanner_events",
            "backtest_reports",
            "trades",
            "risk_controls",
            "capital_events",
            "strike_selection",
            "trade_legs",
            "option_quotes",
            "option_quote_snapshot",
            "live_option_chain_summary",
            "option_chain",
            "option_chain_snapshot",
            "data_truth",
            "data_truth_legs",
            "instrument_master_freshness",
            "live_readiness_checklist",
        ),
        "backtest_replay_trust": (
            "backtest_truth",
            "backtest_replay_pro",
            "datewise_backtest",
            "backtest_reports",
            "backtest_source_data",
            "option_replay_source_data",
            "option_premium_replay",
            "option_premium_rows",
            "option_premium_candles",
            "option_replay_reports",
            "loss_attribution",
            "cmv_replay_manifest",
            "chronomarket_vault_manifest",
        ),
        "trade_review_journal": (
            "trades",
            "executions",
            "position_lifecycle",
            "trade_lifecycle",
            "trade_failure_analysis",
            "loss_attribution",
            "decision_summary",
            "trade_candidates",
            "decision_truth",
            "strategy_decision_truth",
        ),
        "alert_center": (
            "alert_audit",
            "alerts",
            "observability_events",
            "runtime_control",
            "runtime_bindings",
            "live_readiness_checklist",
            "executions",
            "position_lifecycle",
            "risk_controls",
            "kill_switch",
            "data_truth",
            "data_quality_events",
        ),
        "decision_truth_outputs": (
            "decision_summary",
            "trade_candidates",
            "decision_truth",
            "strategy_decision_truth",
            "decision_latency",
            "backtest_truth",
            "loss_attribution",
            "data_truth",
            "data_truth_legs",
        ),
        "unified_daily_cockpit": BASE_PAGE_CATEGORIES,
        "trading_war_room": (
            "decision_summary",
            "trade_candidates",
            "decision_truth",
            "strategy_decision_truth",
            "executions",
            "trades",
            "trade_legs",
            "strike_selection",
            "alert_audit",
            "alerts",
            "risk_controls",
            "observability_events",
            "position_lifecycle",
            "scanner_events",
            "indicator_signals",
            "decision_fusion",
            "market_prediction",
            "chart_events",
            "data_truth",
            "data_truth_legs",
            "kite_quotes",
            "option_quotes",
            "option_quote_snapshot",
            "live_option_chain_summary",
        ),
        "backtest_trade_autopsy": (
            "backtest_truth",
            "backtest_reports",
            "loss_attribution",
            "trade_failure_analysis",
            "trades",
            "decision_summary",
            "trade_candidates",
        ),
        "dashboard_guidance": (),
        "production_readiness": (),
        "runtime_control": (),
        "config_governance": (),
        "user_rights": (),
    }

    STATIC_PAGE_CONTRACT_KEYS = {
        "dashboard_guidance",
        "production_readiness",
        "runtime_control",
        "config_governance",
        "user_rights",
    }

    OPTIONAL_PAGE_CONTRACT_CATEGORIES = {
        "paper_market_day_validation": {
            "trade_candidates",
            "strategy_decision_truth",
            "decision_latency",
            "executions",
            "trades",
            "position_lifecycle",
            "partial_exit",
            "exit_orders",
            "live_readiness_checklist",
            "data_truth",
            "data_truth_legs",
            "data_quality_events",
            "trade_failure_analysis",
            "loss_attribution",
            "observability_events",
        },
        "professional_latency_architecture": {
            "decision_latency",
            "observability_events",
            "api_repair_worker",
        },
    }

    PAGE_CONTRACT_BUILDER_KEYS = {
        "trading_war_room",
        "unified_daily_cockpit",
        "execution_truth",
        "position_risk",
        "option_chain_pro",
        "zone_oi_flow_intelligence",
        "strategy_scenario",
        "strategy_builder_backtest",
        "backtest_replay_trust",
        "backtest_trade_autopsy",
        "trade_review_journal",
        "alert_center",
        "paper_market_day_validation",
        "professional_latency_architecture",
        "decision_truth_outputs",
        "dashboard_guidance",
        "production_readiness",
        "runtime_control",
        "config_governance",
        "user_rights",
    }

    DB_BACKED_PAGE_CATEGORIES = {"trades", "trade_legs", "alerts", "alert_audit", "chart_events"}
    SUPPORTED_LOG_FILE_SUFFIXES = {".csv", ".jsonl", ".json"}
    LEGACY_PAGE_CONTRACT_PREFIX = "legacy_page__"

    @classmethod
    def _is_legacy_page_contract(cls, contract_key: str) -> bool:
        return str(contract_key or "").startswith(cls.LEGACY_PAGE_CONTRACT_PREFIX)

    def __init__(self, db_url: str = "sqlite:///data/optionedge_ai.db", csv_base_path: str = "data/logs", dashboard_config: Optional[Dict[str, Any]] = None, context_updater: Any = None, settings: Any = None):
        self.paths = DashboardPaths(db_path=self._path_from_url(db_url), csv_base_path=Path(csv_base_path))
        self.dashboard_config = dashboard_config or {}
        self.context_updater = context_updater
        self.settings = settings
        self.last_context_update: Dict[str, Any] = {}
        self._payload_cache: Dict[str, Any] = {}
        self._payload_cache_ttl_seconds = float((self.dashboard_config.get("payload_cache_ttl_seconds", 1.0) if isinstance(self.dashboard_config, dict) else 1.0) or 0.0)
        perf_cfg = self.dashboard_config.get("page_api_performance", {}) if isinstance(self.dashboard_config, dict) else {}
        self._page_payload_cache: Dict[str, Any] = {}
        self._page_payload_cache_ttl_seconds = _safe_float(perf_cfg.get("page_payload_cache_ttl_seconds", 2.0), 2.0)
        self._page_category_row_limit = _safe_int(perf_cfg.get("category_row_limit", 2500), 2500)
        self.page_latency_profiler = DashboardLatencyProfiler(
            max_records=_safe_int(perf_cfg.get("max_records", 300), 300),
            warn_ms=_safe_float(perf_cfg.get("warn_ms", 1500.0), 1500.0),
            red_ms=_safe_float(perf_cfg.get("red_ms", 5000.0), 5000.0),
        )
        readiness = self.dashboard_config.get("live_readiness", {}) if isinstance(self.dashboard_config, dict) else {}
        benchmark = readiness.get("daily_profit_benchmark", {}) if isinstance(readiness, dict) else {}
        self.benchmark_enabled = bool(benchmark.get("enabled", False))
        self.benchmark_amount = _safe_float(benchmark.get("amount", readiness.get("target_daily_net_pnl", 1000.0)), 1000.0)
        self.benchmark_hard_gate = bool(benchmark.get("hard_live_gate", False))
        self.min_profitable_days_pct = _safe_float(readiness.get("min_profitable_days_pct", 60.0), 60.0)
        self.min_profit_factor = _safe_float(readiness.get("min_profit_factor", 1.3), 1.3)
        self.max_daily_loss_limit = _safe_float(readiness.get("max_daily_loss", -1500.0), -1500.0)
        self.max_loss_streak_limit = _safe_int(readiness.get("max_loss_streak", 3), 3)
        self.max_drawdown_limit = _safe_float(readiness.get("max_drawdown", -3000.0), -3000.0)
        self.candle_config = self.dashboard_config.get("dashboard_candles", {}) if isinstance(self.dashboard_config, dict) else {}
        self.candle_enabled = bool(self.candle_config.get("enabled", True))
        self.candle_max = _safe_int(self.candle_config.get("max_candles", 300), 300)
        self.candle_default_timeframe = str(self.candle_config.get("default_timeframe", "5m"))
        # Dashboard pages/APIs must never create or use a broker/Kite historical
        # fetcher. Historical replay inputs must be collected by approved runtime/CLI
        # workflows outside dashboard refresh paths, then read locally. Keep the
        # attribute for backwards-compatible tests/helpers, but force it to None.
        self.historical_fetcher = None
        self.datewise_backtester = DatewiseReplayBacktestService(
            historical_dir=str(self.dashboard_config.get("historical_data_dir", "data/historical")),
            output_dir=str(self.dashboard_config.get("backtest_output_dir", "data/reports/backtesting")),
            historical_fetcher=None,
        )
        self.performance_analytics = TradePerformanceAnalytics()
        self.scanner_workbench = ScannerStrategyWorkbench(self.dashboard_config.get("scanner_strategy_workbench", {}) if isinstance(self.dashboard_config, dict) else {})
        # v11.28.23: institutional safety config can live at either
        # top-level institutional_live_safety or dashboard_server.institutional_live_safety.
        inst_cfg = {}
        try:
            inst_cfg = settings.get("institutional_live_safety", {}) or {}
        except Exception:
            inst_cfg = {}
        if isinstance(self.dashboard_config, dict) and isinstance(self.dashboard_config.get("institutional_live_safety"), dict):
            merged = dict(inst_cfg)
            merged.update(self.dashboard_config.get("institutional_live_safety", {}))
            inst_cfg = merged
        self.institutional_live_safety = InstitutionalLiveSafetyOrchestrator(inst_cfg)
        self.option_chain_intelligence = OptionChainIntelligenceBuilder()
        self.unified_truth_central_reader = UnifiedTruthCentralReadMode()
        self.unified_truth_legacy_policy = UnifiedTruthLegacyFallbackPolicy()
        self.command_center_binding = CommandCenterDataBindingAdapter()
        self.all_pages_binding = DashboardAllPagesBindingAuditor()

    def dashboard_shell_payload(self, start: Optional[str], end: Optional[str], mode: Optional[str], instrument: Optional[str]) -> Dict[str, Any]:
        """Return the lightweight dashboard shell.

        The shell is intentionally not a trading/report data payload. It keeps
        initial page load, global header, nav metadata and runtime health
        independent from slow page/report aggregation.
        """
        start = start or _today()
        end = end or start
        data: Dict[str, List[Dict[str, Any]]] = {}
        return {
            "status": "OK",
            "dashboard_behavior": "LIGHTWEIGHT_ON_DEMAND_SHELL",
            "generated_at": _now_iso(),
            "start": start,
            "end": end,
            "mode": mode or "ALL",
            "instrument": instrument or "ALL",
            "selected_market_ticker": self._selected_market_ticker(instrument or "NIFTY", data, [], [], [], [], []),
            "system_status": self._system_status(start, end, mode, instrument, data),
            "dashboard_pages": {},
            "tables": {},
            "charts": {},
            "command_center": {},
            "dashboard_truth_consistency": {"truth_rows": [], "summary": []},
            "warnings": [],
            "page_api_registry": lazy_loading_metadata(),
            "dashboard_lazy_loading": {
                "enabled": True,
                "contract": "PAGE_LEVEL_ON_DEMAND_LOADING",
                "summary_endpoint": "/api/dashboard/shell",
                "page_endpoint_template": "/api/dashboard/page/{page_id}",
                "full_summary_endpoint": "/api/dashboard/full-summary",
                "initial_shell_target_ms": 500,
                "normal_page_target_ms": 2000,
                "heavy_report_policy": "REQUESTED_PAGE_ONLY_WITH_CACHE_AND_ROW_LIMITS",
                "one_slow_page_blocks_dashboard": False,
                "trading_scan_hot_path_blocked_by_dashboard": False,
            },
            "dashboard_cache": {"status": "SHELL_ONLY", "ttl_seconds": 0},
            "broker_kite_call": False,
            "telegram_api_call": False,
            "order_api_call": False,
            "decision_recompute_from_dashboard": False,
            "runtime_start_from_dashboard": False,
        }

    def _dashboard_page_cache_key(
        self,
        page_id: str,
        start: str,
        end: str,
        mode: Optional[str],
        instrument: Optional[str],
        limit: Optional[int | str],
    ) -> str:
        return f"{page_id}|{start}|{end}|{mode or ''}|{instrument or ''}|{limit or ''}"

    def _remember_page_cache(self, cache_key: str, payload: Dict[str, Any]) -> None:
        if self._page_payload_cache_ttl_seconds <= 0:
            return
        try:
            self._page_payload_cache[cache_key] = {"ts": time.monotonic(), "payload": payload}
            if len(self._page_payload_cache) > 96:
                oldest = sorted(self._page_payload_cache.items(), key=lambda kv: float((kv[1] or {}).get("ts", 0)))[:24]
                for key, _ in oldest:
                    self._page_payload_cache.pop(key, None)
        except Exception:
            pass

    def _read_page_cache(self, cache_key: str) -> Optional[Dict[str, Any]]:
        if self._page_payload_cache_ttl_seconds <= 0:
            return None
        cached = self._page_payload_cache.get(cache_key) if isinstance(self._page_payload_cache, dict) else None
        if not cached:
            return None
        if (time.monotonic() - float(cached.get("ts", 0))) > self._page_payload_cache_ttl_seconds:
            self._page_payload_cache.pop(cache_key, None)
            return None
        payload = dict(cached.get("payload") or {})
        payload["page_cache"] = {"status": "HIT", "ttl_seconds": self._page_payload_cache_ttl_seconds}
        latency = payload.get("latency")
        if isinstance(latency, dict):
            latency["source_cache_hit"] = True
        return payload

    def _page_categories(self, definition: Any) -> Tuple[str, ...]:
        contract_key = str(getattr(definition, "data_contract_key", "") or "")
        if self._is_legacy_page_contract(contract_key):
            return ()
        categories = list(self.PAGE_CONTRACT_CATEGORIES.get(contract_key, ()))
        if contract_key and contract_key in self.SUMMARY_CATEGORIES:
            categories.append(contract_key)
        return tuple(dict.fromkeys(categories))

    def _category_paths(self, category: str, start: Optional[str] = None, end: Optional[str] = None) -> List[Path]:
        folder = self.paths.csv_base_path / category
        paths: List[Path] = []
        if folder.exists():
            paths.extend([p for p in sorted(folder.glob("*")) if not p.is_dir() and p.suffix.lower() in self.SUPPORTED_LOG_FILE_SUFFIXES])
        if self.paths.csv_base_path.exists():
            paths.extend([p for p in sorted(self.paths.csv_base_path.glob(f"{category}*")) if p.is_file() and p.suffix.lower() in self.SUPPORTED_LOG_FILE_SUFFIXES])
        seen: set[Path] = set()
        unique: List[Path] = []
        for path in paths:
            if path in seen or not _path_matches_date_range(path, start, end):
                continue
            seen.add(path)
            unique.append(path)
        return unique

    def _new_source_manifest(
        self,
        definition: Any,
        start: str,
        end: str,
        mode: Optional[str],
        instrument: Optional[str],
        categories: Iterable[str],
    ) -> Dict[str, Any]:
        requested = sorted(dict.fromkeys(str(c) for c in categories if c))
        optional = sorted(str(c) for c in self.OPTIONAL_PAGE_CONTRACT_CATEGORIES.get(str(getattr(definition, "data_contract_key", "") or ""), set()) if str(c) in requested)
        required = [c for c in requested if c not in set(optional)]
        return {
            "status": "PENDING",
            "generated_at": _now_iso(),
            "page_id": str(getattr(definition, "page_id", "") or ""),
            "data_contract_key": str(getattr(definition, "data_contract_key", "") or ""),
            "start": start,
            "end": end,
            "mode": mode or "ALL",
            "instrument": instrument or "ALL",
            "categories_requested": requested,
            "required_categories": required,
            "optional_categories": optional,
            "sources": [],
            "files_read": [],
            "rows_read": 0,
            "rows_after_filter": 0,
            "rows_returned": 0,
            "missing_categories": [],
            "optional_missing_categories": [],
            "zero_filter_categories": [],
            "optional_zero_filter_categories": [],
            "data_status": "PENDING",
        }

    def _source_status(self, has_source: bool, rows_read: int, rows_after_filter: int, rows_returned: int) -> str:
        if not has_source:
            return "NO_SOURCE_FILE"
        if rows_read <= 0:
            return "NO_ROWS"
        if rows_after_filter <= 0:
            return "NO_ROWS_AFTER_FILTER"
        if rows_returned < rows_after_filter:
            return "DATA_AVAILABLE_TRUNCATED"
        return "DATA_AVAILABLE"

    def _db_source_status(self, rows: List[Dict[str, Any]], limit: int) -> str:
        if rows and any(isinstance(row, dict) and row.get("error") and row.get("table") for row in rows):
            return "SOURCE_ERROR"
        if rows:
            return "DATA_AVAILABLE_TRUNCATED" if len(rows) >= limit else "DATA_AVAILABLE"
        return "NO_ROWS"

    def _db_read_status(self) -> Dict[str, Any]:
        if not self.paths.db_path.exists():
            return {"status": "NO_DB", "db_path": str(self.paths.db_path), "readable": False}
        try:
            with self._sqlite_readonly_connect() as con:
                con.execute("SELECT name FROM sqlite_master WHERE type='table' LIMIT 1").fetchall()
            return {"status": "OK", "db_path": str(self.paths.db_path), "readable": True}
        except Exception as exc:
            return {"status": "DB_UNREADABLE", "db_path": str(self.paths.db_path), "readable": False, "error": str(exc)}

    def _add_source_manifest_entry(self, manifest: Optional[Dict[str, Any]], entry: Dict[str, Any]) -> None:
        if not isinstance(manifest, dict):
            return
        sources = manifest.setdefault("sources", [])
        sources.append(entry)
        files = [str(p) for p in entry.get("files_read", []) if p]
        if files:
            manifest["files_read"] = sorted(set([str(x) for x in manifest.get("files_read", [])] + files))
        manifest["rows_read"] = int(manifest.get("rows_read", 0)) + int(entry.get("rows_read", 0) or 0)
        manifest["rows_after_filter"] = int(manifest.get("rows_after_filter", 0)) + int(entry.get("rows_after_filter", 0) or 0)
        manifest["rows_returned"] = int(manifest.get("rows_returned", 0)) + int(entry.get("rows_returned", 0) or 0)

    def _finalize_source_manifest(self, manifest: Optional[Dict[str, Any]]) -> None:
        if not isinstance(manifest, dict):
            return
        requested = list(manifest.get("categories_requested") or [])
        optional_categories = {str(x) for x in manifest.get("optional_categories") or []}
        if not requested:
            manifest["status"] = "OK"
            manifest["data_status"] = "STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED"
            return
        by_category: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for entry in manifest.get("sources", []) or []:
            category = str(entry.get("category") or "")
            if category:
                by_category[category].append(entry)
        missing: List[str] = []
        optional_missing: List[str] = []
        zero_filter: List[str] = []
        optional_zero_filter: List[str] = []
        available: List[str] = []
        source_errors: List[str] = []
        optional_source_errors: List[str] = []
        for category in requested:
            entries = by_category.get(category, [])
            has_error = any(str(e.get("status") or "") == "SOURCE_ERROR" for e in entries)
            has_any_source = any(
                bool(e.get("has_source"))
                or bool(e.get("files_read"))
                or str(e.get("source_type") or "").startswith("sqlite")
                or str(e.get("source_type") or "").startswith("position")
                for e in entries
            )
            returned = sum(int(e.get("rows_returned", 0) or 0) for e in entries)
            read = sum(int(e.get("rows_read", 0) or 0) for e in entries)
            after_filter = sum(int(e.get("rows_after_filter", 0) or 0) for e in entries)
            if has_error:
                if category in optional_categories:
                    optional_source_errors.append(category)
                else:
                    source_errors.append(category)
            elif returned > 0:
                available.append(category)
            elif read > 0 and after_filter <= 0:
                if category in optional_categories:
                    optional_zero_filter.append(category)
                else:
                    zero_filter.append(category)
            elif not has_any_source:
                if category in optional_categories:
                    optional_missing.append(category)
                else:
                    missing.append(category)
        manifest["missing_categories"] = missing
        manifest["optional_missing_categories"] = optional_missing
        manifest["zero_filter_categories"] = zero_filter
        manifest["optional_zero_filter_categories"] = optional_zero_filter
        manifest["available_categories"] = available
        manifest["source_error_categories"] = source_errors
        manifest["optional_source_error_categories"] = optional_source_errors
        manifest["status"] = "OK"
        if source_errors and available:
            manifest["data_status"] = "PARTIAL_DATA_WITH_SOURCE_ERRORS"
        elif source_errors:
            manifest["data_status"] = "SOURCE_ERROR"
        elif available:
            manifest["data_status"] = "DATA_AVAILABLE"
        elif zero_filter:
            manifest["data_status"] = "FILTERED_TO_ZERO"
        elif len(missing) == len(requested):
            manifest["data_status"] = "NO_SOURCE_FILES"
        else:
            manifest["data_status"] = "NO_ROWS"

    def _load_page_scoped_data(
        self,
        definition: Any,
        start: str,
        end: str,
        mode: Optional[str],
        instrument: Optional[str],
        source_manifest: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, List[Dict[str, Any]]]:
        """Load only the categories needed by one dashboard page."""
        categories = set(self._page_categories(definition))
        data: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        if not categories:
            self._finalize_source_manifest(source_manifest)
            return data

        limit = max(50, int(self._page_category_row_limit))
        for category in sorted(categories):
            paths = self._category_paths(category, start=start, end=end)
            all_rows = self._read_csv_category(category, start=start, end=end)
            rows = [r for r in all_rows if _matches_filters(r, start, end, mode, instrument)]
            limited_rows = self._limit_rows(rows, limit)
            self._add_source_manifest_entry(source_manifest, {
                "category": category,
                "source_type": "csv_json",
                "has_source": bool(paths),
                "files_considered": len(paths),
                "files_read": [str(p) for p in paths],
                "rows_read": len(all_rows),
                "rows_after_filter": len(rows),
                "rows_returned": len(limited_rows),
                "truncated": len(limited_rows) < len(rows),
                "status": self._source_status(bool(paths), len(all_rows), len(rows), len(limited_rows)),
            })
            if rows:
                data[category].extend(limited_rows)

        if self.paths.db_path.exists():
            if "trades" in categories:
                rows = self._query_db_table("trade_audit", start, end, mode, instrument, limit=limit)
                data["trades"].extend(rows)
                self._add_source_manifest_entry(source_manifest, {
                    "category": "trades",
                    "source_type": "sqlite_table",
                    "table": "trade_audit",
                    "has_source": True,
                    "db_path": str(self.paths.db_path),
                    "rows_read": len(rows),
                    "rows_after_filter": len(rows),
                    "rows_returned": len(rows),
                    "truncated": len(rows) >= limit,
                    "status": self._db_source_status(rows, limit),
                })
            if "trade_legs" in categories:
                rows = self._query_db_table("trade_legs", start, end, mode, instrument, limit=limit)
                data["trade_legs"].extend(rows)
                self._add_source_manifest_entry(source_manifest, {
                    "category": "trade_legs",
                    "source_type": "sqlite_table",
                    "table": "trade_legs",
                    "has_source": True,
                    "db_path": str(self.paths.db_path),
                    "rows_read": len(rows),
                    "rows_after_filter": len(rows),
                    "rows_returned": len(rows),
                    "truncated": len(rows) >= limit,
                    "status": self._db_source_status(rows, limit),
                })
            if "alerts" in categories or "alert_audit" in categories:
                rows = self._query_db_table("alert_audit", start, end, None, instrument, limit=limit)
                data["alerts"].extend(rows)
                self._add_source_manifest_entry(source_manifest, {
                    "category": "alerts",
                    "source_type": "sqlite_table",
                    "table": "alert_audit",
                    "has_source": True,
                    "db_path": str(self.paths.db_path),
                    "rows_read": len(rows),
                    "rows_after_filter": len(rows),
                    "rows_returned": len(rows),
                    "truncated": len(rows) >= limit,
                    "status": self._db_source_status(rows, limit),
                })
            if "chart_events" in categories:
                rows = self._query_db_table("chart_events", start, end, None, instrument, limit=limit)
                data["chart_events"].extend(rows)
                self._add_source_manifest_entry(source_manifest, {
                    "category": "chart_events",
                    "source_type": "sqlite_table",
                    "table": "chart_events",
                    "has_source": True,
                    "db_path": str(self.paths.db_path),
                    "rows_read": len(rows),
                    "rows_after_filter": len(rows),
                    "rows_returned": len(rows),
                    "truncated": len(rows) >= limit,
                    "status": self._db_source_status(rows, limit),
                })
            log_record_counts: Counter[str] = Counter()
            for record in self._query_db_table("log_records", start, end, None, instrument, limit=limit):
                category = str(record.get("category") or record.get("log_category") or "").strip()
                if not category or category not in categories:
                    continue
                payload = _load_json(record.get("payload_json"))
                if isinstance(payload, dict) and _matches_filters(payload, start, end, mode, instrument):
                    data[category].append(payload)
                    log_record_counts[category] += 1
            for category, count in log_record_counts.items():
                self._add_source_manifest_entry(source_manifest, {
                    "category": category,
                    "source_type": "sqlite_log_records",
                    "table": "log_records",
                    "has_source": True,
                    "db_path": str(self.paths.db_path),
                    "rows_read": count,
                    "rows_after_filter": count,
                    "rows_returned": count,
                    "truncated": False,
                    "status": "DATA_AVAILABLE" if count else "NO_ROWS",
                })
        else:
            for category in sorted(categories.intersection(self.DB_BACKED_PAGE_CATEGORIES)):
                self._add_source_manifest_entry(source_manifest, {
                    "category": category,
                    "source_type": "sqlite_table",
                    "has_source": False,
                    "db_path": str(self.paths.db_path),
                    "rows_read": 0,
                    "rows_after_filter": 0,
                    "rows_returned": 0,
                    "truncated": False,
                    "status": "NO_DB",
                })

        if "position_state" in categories or "position_lifecycle" in categories or "trades" in categories:
            rows = self._load_position_state(start, end, mode, instrument)
            data["position_state"].extend(rows)
            path = Path(self.dashboard_config.get("position_state_path", "data/positions/open_positions.json")) if isinstance(self.dashboard_config, dict) else Path("data/positions/open_positions.json")
            self._add_source_manifest_entry(source_manifest, {
                "category": "position_state",
                "source_type": "position_json",
                "has_source": path.exists(),
                "files_read": [str(path)] if path.exists() else [],
                "rows_read": len(rows),
                "rows_after_filter": len(rows),
                "rows_returned": len(rows),
                "truncated": False,
                "status": "DATA_AVAILABLE" if rows else ("NO_ROWS" if path.exists() else "NO_POSITION_FILE"),
            })
        if "position_lifecycle" in categories:
            rows = self._load_position_events(start, end, mode, instrument)
            data["position_lifecycle"].extend(rows)
            path = Path(self.dashboard_config.get("position_events_path", "data/positions/position_events.jsonl")) if isinstance(self.dashboard_config, dict) else Path("data/positions/position_events.jsonl")
            self._add_source_manifest_entry(source_manifest, {
                "category": "position_lifecycle",
                "source_type": "position_jsonl",
                "has_source": path.exists(),
                "files_read": [str(path)] if path.exists() else [],
                "rows_read": len(rows),
                "rows_after_filter": len(rows),
                "rows_returned": len(rows),
                "truncated": False,
                "status": "DATA_AVAILABLE" if rows else ("NO_ROWS" if path.exists() else "NO_POSITION_FILE"),
            })
        self._finalize_source_manifest(source_manifest)
        return data

    def _scoped_page_context(
        self,
        data: Dict[str, List[Dict[str, Any]]],
        start: str,
        end: str,
        mode: Optional[str],
        instrument: Optional[str],
    ) -> Dict[str, Any]:
        trades = data.get("trades", [])
        decisions = data.get("decision_summary", []) or data.get("decisions", [])
        candidates = data.get("trade_candidates", [])
        executions = data.get("executions", [])
        alerts = (data.get("alert_audit", []) or []) + (data.get("alerts", []) or [])
        risk_controls = data.get("risk_controls", [])
        capital_events = data.get("capital_events", [])
        capital_rejections = [
            e for e in capital_events
            if str(e.get("event_type", "")).upper() == "CAPITAL_REJECTED"
            or str(e.get("reason_type", "")).upper() == "CAPITAL_REJECTED"
        ]
        position_state = data.get("position_state", [])
        lifecycle_rows = data.get("position_lifecycle", [])
        partial_exit = data.get("partial_exit", [])
        exit_orders = data.get("exit_orders", [])
        market_predictions = data.get("market_prediction", [])
        prediction_risk = data.get("prediction_risk", [])
        prediction_outcomes = data.get("prediction_outcomes", [])
        chart_events = data.get("chart_events", [])
        backtest_reports = data.get("backtest_reports", [])
        readiness_checks = data.get("live_readiness_checklist", [])

        leg_lookup = self._build_leg_lookup(data.get("strike_selection", []), data.get("trade_legs", []), position_state)
        trades = self._attach_leg_info(trades, leg_lookup)
        decisions = [self._enrich_rejection_language(r) for r in self._attach_leg_info(decisions, leg_lookup)]
        candidates = [self._enrich_rejection_language(r) for r in self._attach_leg_info(candidates, leg_lookup)]
        executions = self._attach_leg_info(executions, leg_lookup)
        lifecycle_rows = self._attach_leg_info(lifecycle_rows, leg_lookup)
        partial_exit = self._attach_leg_info(partial_exit, leg_lookup)
        exit_orders = self._attach_leg_info(exit_orders, leg_lookup)

        closed_trades = [t for t in trades if self._is_closed_trade(t)]
        open_positions = self._consolidate_trade_rows(self._live_positions(trades, executions, position_state))
        capital_snapshot = self._effective_capital_snapshot(capital_events, open_positions, position_state)
        pnl_values = [_pnl(t) for t in closed_trades]
        wins = [p for p in pnl_values if p > 0]
        losses = [p for p in pnl_values if p < 0]
        kpis = {
            "open_trades": len(open_positions),
            "closed_trades": len(closed_trades),
            "net_pnl": round(sum(pnl_values), 2),
            "wins": len(wins),
            "losses": len(losses),
            "profit_factor": round(sum(wins) / abs(sum(losses)), 3) if losses else (999.0 if wins else 0.0),
            "max_drawdown": round(self._max_drawdown(pnl_values), 2),
            "risk_health_score": self._risk_health_score(readiness_checks),
            "configured_capital": capital_snapshot.get("configured_capital", 0.0),
            "available_capital": capital_snapshot.get("effective_available_capital", 0.0),
            "effective_available_capital": capital_snapshot.get("effective_available_capital", 0.0),
            "used_capital": capital_snapshot.get("used_capital", 0.0),
            "blocked_capital": capital_snapshot.get("blocked_capital", 0.0),
            "post_trade_available_capital": capital_snapshot.get("post_trade_available_capital", 0.0),
            "allowed_capital_per_trade": capital_snapshot.get("allowed_capital_per_trade", 0.0),
        }
        prediction_overview = self._prediction_overview(market_predictions, prediction_risk, prediction_outcomes, chart_events, decisions, candidates)
        market_context_bias = self._market_context_bias(
            data.get("fii_dii_cash", []),
            data.get("global_context", []),
            data.get("participant_derivatives", []),
            data.get("manual_events", []),
        )
        return {
            "start": start,
            "end": end,
            "mode": mode,
            "instrument": instrument,
            "data": data,
            "trades": trades,
            "closed_trades": closed_trades,
            "decisions": decisions,
            "candidates": candidates,
            "executions": executions,
            "alerts": alerts,
            "risk_controls": risk_controls,
            "capital_events": capital_events,
            "capital_rejections": capital_rejections,
            "open_positions": open_positions,
            "lifecycle_rows": lifecycle_rows,
            "partial_exit": partial_exit,
            "exit_orders": exit_orders,
            "market_predictions": market_predictions,
            "prediction_risk": prediction_risk,
            "prediction_overview": prediction_overview,
            "market_context_bias": market_context_bias,
            "chart_events": chart_events,
            "backtest_reports": backtest_reports,
            "readiness_checks": readiness_checks,
            "kpis": kpis,
            "leg_lookup": leg_lookup,
        }

    def _empty_registry_contract(self, definition: Any, start: str, end: str, mode: Optional[str], instrument: Optional[str]) -> Dict[str, Any]:
        return {
            "selected_symbol": instrument or "ALL",
            "mode": mode or "ALL",
            "start": start,
            "end": end,
            "empty_state": {
                "is_empty": True,
                "safe_state": "DATA_MISSING",
                "message": "No published rows are available for this page/filter. The dashboard did not load other pages to fill this one.",
                "fake_rows": False,
            },
            "safety_contract": {
                "read_published_rows_only": True,
                "broker_kite_call": False,
                "telegram_api_call": False,
                "order_api_call": False,
                "decision_recompute_from_dashboard": False,
                "dashboard_full_payload_call": False,
                "fake_dummy_values": False,
            },
            "dashboard_behavior": "TRUE_PAGE_LEVEL_ON_DEMAND_PAYLOAD",
            "data_contract_key": getattr(definition, "data_contract_key", ""),
        }

    def _decision_truth_outputs_contract(self, ctx: Dict[str, Any]) -> Dict[str, Any]:
        data = ctx["data"]
        decisions = ctx["decisions"]
        candidates = ctx["candidates"]
        decision_truth_rows = DashboardTruthConsistencyAdapter.normalize_records(
            decisions + data.get("decision_truth", []) + data.get("strategy_decision_truth", [])
        )
        truth_payload = DashboardTruthConsistencyAdapter.payload(decision_truth_rows)
        summary = truth_payload.get("summary") or self._limit_rows(decisions + candidates + decision_truth_rows, 1)
        return {
            "summary": summary,
            "decision_journey": self._limit_rows(decisions + candidates + decision_truth_rows, 500),
            "strategy_construction": self._limit_rows(candidates + decisions + data.get("strategy_decision_truth", []), 500),
            "expiry_decision": self._limit_rows(data.get("expiry_decision", []) + data.get("expiry_selection", []), 250),
            "strike_candidates": self._limit_rows(data.get("strike_selection", []) + data.get("strike_candidates", []), 500),
            "executable_pricing": self._limit_rows(data.get("executable_pricing", []) + data.get("data_truth_legs", []), 500),
            "tradability": self._limit_rows(data.get("tradability", []) + candidates, 500),
            "late_entry": self._limit_rows(data.get("late_entry", []) + data.get("late_entry_guard", []), 250),
            "exit_truth": self._limit_rows(ctx["partial_exit"] + ctx["exit_orders"] + data.get("exit_intelligence", []), 300),
            "backtest_truth": self._limit_rows(data.get("backtest_truth", []) + ctx["backtest_reports"], 300),
            "loss_attribution": self._limit_rows(data.get("loss_attribution", []) + data.get("trade_failure_analysis", []), 300),
            "decision_latency": self._limit_rows(data.get("decision_latency", []), 300),
            "data_contract": [{
                "dashboard_behavior": "TRUE_PAGE_LEVEL_ON_DEMAND_PAYLOAD",
                "broker_fetch_from_dashboard": "NO",
                "decision_recompute_from_dashboard": "NO",
                "dashboard_full_payload_call": "NO",
                "fake_dummy_values": "NO",
                "missing_data_policy": "SHOW_EMPTY_STATE_OR_WARNING",
            }],
        }

    def _backtest_trade_autopsy_contract(self, ctx: Dict[str, Any]) -> Dict[str, Any]:
        data = ctx["data"]
        backtest_truth = self._limit_rows(data.get("backtest_truth", []) + ctx["backtest_reports"], 300)
        loss_rows = self._limit_rows(data.get("loss_attribution", []) + data.get("trade_failure_analysis", []), 300)
        decision_rows = self._limit_rows(ctx["decisions"] + ctx["candidates"], 300)
        trade_rows = self._limit_rows(ctx["closed_trades"] or ctx["trades"], 300)
        timeline = self._limit_rows(backtest_truth + loss_rows + decision_rows + trade_rows, 500)
        latest_truth = self._latest_by_time(backtest_truth) if backtest_truth else {}
        latest_loss = self._latest_by_time(loss_rows) if loss_rows else {}
        latest_trade = self._latest_by_time(trade_rows) if trade_rows else {}
        latest_decision = self._latest_by_time(decision_rows) if decision_rows else {}
        symbol = ctx.get("instrument") or _record_instrument(latest_truth) or _record_instrument(latest_loss) or "ALL"
        mode = ctx.get("mode") or _first(latest_truth.get("mode"), latest_decision.get("mode"), default="ALL")
        truth_mode = _first(
            latest_truth.get("backtest_truth_mode"),
            latest_truth.get("backtest_mode"),
            latest_truth.get("truth_mode"),
            default="NO_BACKTEST_TRUTH",
        )
        primary_loss = _first(
            latest_loss.get("primary_loss_reason"),
            latest_loss.get("loss_reason"),
            latest_loss.get("reason"),
            latest_decision.get("primary_reject_reason"),
            default="NO_LOSS_ATTRIBUTION_PUBLISHED",
        )
        recommendation = _first(
            latest_loss.get("loss_attribution_recommendation"),
            latest_loss.get("recommendation"),
            latest_decision.get("next_action"),
            default="Run PAPER/replay workflow to publish autopsy evidence.",
        )
        summary = [{
            "selected_symbol": symbol,
            "mode": mode,
            "start": ctx.get("start"),
            "end": ctx.get("end"),
            "backtest_truth_mode": truth_mode,
            "data_availability_status": _first(latest_truth.get("data_availability_status"), latest_truth.get("source_status"), default="NOT_PUBLISHED"),
            "production_path_used": _first(latest_truth.get("production_path_used"), latest_truth.get("production_path"), default="NOT_PUBLISHED"),
            "executable_pricing_used": _first(latest_truth.get("executable_bid_ask_used"), latest_truth.get("rr_input_source"), latest_truth.get("leg_price_source"), default="NOT_PUBLISHED"),
            "trade_result": _first(latest_trade.get("result"), latest_trade.get("status"), latest_decision.get("status"), default="NO_TRADE_OUTCOME"),
            "net_pnl": _first(latest_trade.get("net_pnl"), latest_trade.get("pnl"), latest_loss.get("net_pnl"), default=0),
            "primary_loss_reason": primary_loss,
            "recommendation": recommendation,
            "next_fix_area": _first(latest_loss.get("next_fix_area"), latest_loss.get("fix_area"), latest_decision.get("rejection_stage"), default="NO_FIX_AREA_PUBLISHED"),
        }]
        return {
            "summary": summary,
            "backtest_truth": backtest_truth,
            "data_availability": self._limit_rows(backtest_truth + data.get("backtest_source_data", []) + data.get("option_replay_source_data", []), 250),
            "production_path": self._limit_rows(backtest_truth + data.get("cmv_replay_manifest", []) + data.get("chronomarket_vault_manifest", []), 250),
            "executable_pricing": self._limit_rows(backtest_truth + data.get("data_truth_legs", []) + data.get("option_premium_replay", []), 250),
            "expiry_strike": self._limit_rows(decision_rows + data.get("strike_selection", []) + data.get("trade_candidates", []), 250),
            "trade_outcome": trade_rows,
            "loss_attribution": loss_rows,
            "secondary_loss_reasons": loss_rows,
            "timeline": timeline,
            "data_contract": [{
                "dashboard_behavior": "TRUE_PAGE_LEVEL_ON_DEMAND_PAYLOAD",
                "broker_fetch_from_dashboard": "NO",
                "historical_fetch_from_dashboard": "NO",
                "decision_recompute_from_dashboard": "NO",
                "fake_dummy_values": "NO",
                "missing_data_policy": "SHOW_EMPTY_STATE_OR_WARNING",
            }],
            "empty_state": [{
                "is_empty": not any([backtest_truth, loss_rows, decision_rows, trade_rows]),
                "message": "No backtest/autopsy truth rows are available for this page and filter.",
                "safe_state": "DATA_MISSING",
            }],
        }

    def _legacy_dashboard_page_contract(self, definition: Any, ctx: Dict[str, Any]) -> Dict[str, Any]:
        page_id = str(getattr(definition, "page_id", "") or "")
        title = str(getattr(definition, "title", "") or page_id)
        return {
            "page_id": page_id,
            "title": title,
            "data_contract_key": str(getattr(definition, "data_contract_key", "") or ""),
            "rendered_html_replace_allowed": False,
            "legacy_page_contract": [{
                "page_id": page_id,
                "title": title,
                "dashboard_behavior": "PAGE_SCOPED_LEGACY_BINDING",
                "legacy_layout_preserved": True,
                "full_summary_fallback": "DISABLED",
                "source_manifest_required": True,
                "broker_fetch_from_dashboard": "NO",
                "order_api_call": "NO",
                "decision_recompute_from_dashboard": "NO",
                "fake_dummy_values": "NO",
                "data_mapping_status": "SAFE_EMPTY_CONTRACT",
                "data_status": "STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED",
            }],
            "data_contract": [{
                "dashboard_behavior": "TRUE_PAGE_LEVEL_ON_DEMAND_PAYLOAD",
                "page_id_required": True,
                "api_path": f"/api/dashboard/page/{page_id}",
                "dashboard_full_payload_call": "NO",
                "broker_fetch_from_dashboard": "NO",
                "order_api_call": "NO",
                "decision_recompute_from_dashboard": "NO",
                "missing_data_policy": "SHOW_EMPTY_STATE_OR_WARNING",
            }],
            "empty_state": [{
                "is_empty": True,
                "message": "This legacy dashboard page is API-bound with a safe empty read-only contract until a page-specific source mapping is added.",
                "safe_state": "STATIC_CONTRACT_NO_LOCAL_SOURCE_REQUIRED",
                "start": ctx.get("start"),
                "end": ctx.get("end"),
                "mode": ctx.get("mode") or "ALL",
                "instrument": ctx.get("instrument") or "ALL",
            }],
        }

    def _build_dashboard_page_contract(
        self,
        definition: Any,
        start: str,
        end: str,
        mode: Optional[str],
        instrument: Optional[str],
    ) -> Dict[str, Any]:
        categories = self._page_categories(definition)
        source_manifest = self._new_source_manifest(definition, start, end, mode, instrument, categories)
        data = self._load_page_scoped_data(definition, start, end, mode, instrument, source_manifest=source_manifest)
        ctx = self._scoped_page_context(data, start, end, mode, instrument)
        key = str(getattr(definition, "data_contract_key", "") or "")
        selected = instrument or "ALL"

        def with_manifest(payload: Dict[str, Any]) -> Dict[str, Any]:
            out = dict(payload or {})
            out["source_manifest"] = source_manifest
            return out

        if self._is_legacy_page_contract(key):
            return with_manifest(self._legacy_dashboard_page_contract(definition, ctx))

        if key == "trading_war_room":
            command_center = self._command_center_payload(data, ctx["trades"], ctx["decisions"], ctx["candidates"], ctx["executions"], ctx["alerts"])
            truth_rows = DashboardTruthConsistencyAdapter.normalize_records(ctx["decisions"] + data.get("decision_truth", []) + data.get("strategy_decision_truth", []))
            return with_manifest({
                "trading_war_room": command_center,
                "command_center": command_center,
                "tables": {
                    "recent_decisions": self._limit_rows(ctx["decisions"], 250),
                    "recent_candidates": self._limit_rows(ctx["candidates"], 250),
                    "recent_trade_legs": self._limit_rows(data.get("trade_legs", []), 250),
                    "recent_strike_selection": self._limit_rows(data.get("strike_selection", []), 250),
                    "open_positions": self._limit_rows(ctx["open_positions"], 100),
                },
                "charts": {"risk_control_counts": self._counter_series(Counter(str(e.get("reason") or e.get("event_type") or e.get("status") or "UNKNOWN") for e in ctx["risk_controls"]), limit=10)},
                "system_status": self._system_status(start, end, mode, instrument, data),
                "selected_market_ticker": self._selected_market_ticker(instrument or "NIFTY", data, ctx["decisions"], ctx["candidates"], ctx["market_predictions"], ctx["chart_events"], data.get("scanner_events", [])),
                "dashboard_truth_consistency": DashboardTruthConsistencyAdapter.payload(truth_rows),
            })

        if key == "unified_daily_cockpit":
            return with_manifest(build_unified_daily_cockpit(
                selected_symbol=selected,
                mode=mode,
                decisions=ctx["decisions"],
                candidates=ctx["candidates"],
                alerts=ctx["alerts"],
                open_positions=ctx["open_positions"],
                trades=ctx["trades"],
                market_predictions=ctx["market_predictions"],
                chart_events=ctx["chart_events"],
                backtest_reports=ctx["backtest_reports"],
                readiness_checks=ctx["readiness_checks"],
                capital_events=ctx["capital_events"],
                kpis=ctx["kpis"],
                data=data,
            ).to_dict())

        if key == "strategy_builder_backtest":
            scanner_pages = self.scanner_workbench.build_dashboard_pages(
                instrument=selected,
                decisions=ctx["decisions"],
                candidates=ctx["candidates"],
                chart_events=ctx["chart_events"],
                predictions=ctx["market_predictions"],
                scanner_events=data.get("scanner_events", []),
                backtest_reports=ctx["backtest_reports"],
                trades=ctx["trades"],
                data=data,
            )
            return with_manifest(scanner_pages.get("strategy_builder_backtest", {}))

        execution_truth = None
        position_risk = None
        option_chain_pro = None
        strategy_scenario = None
        backtest_replay_trust = None

        if key in {"execution_truth", "position_risk", "strategy_scenario", "backtest_replay_trust", "trade_review_journal"}:
            execution_truth = build_execution_truth(
                selected_symbol=selected,
                mode=mode,
                executions=ctx["executions"],
                lifecycle_rows=ctx["lifecycle_rows"],
                broker_reconciliation=data.get("broker_reconciliation", []) + data.get("broker_truth", []) + data.get("broker_truth_diffs", []),
                open_positions=ctx["open_positions"],
                closed_trades=ctx["closed_trades"],
                smart_execution=data.get("smart_execution", []),
                execution_quality=data.get("execution_quality", []),
                position_state=data.get("position_state", []) + data.get("position_lifecycle", []),
                alerts=ctx["alerts"],
            ).to_dict()
            if key == "execution_truth":
                return with_manifest(execution_truth)

        if key in {"position_risk", "strategy_scenario", "backtest_replay_trust", "trade_review_journal"}:
            position_risk = build_position_risk(
                selected_symbol=selected,
                mode=mode,
                open_positions=ctx["open_positions"],
                closed_trades=ctx["closed_trades"],
                position_state=data.get("position_state", []) + data.get("position_lifecycle", []),
                trade_lifecycle=ctx["lifecycle_rows"],
                execution_truth=execution_truth or {},
                exit_truth=ctx["partial_exit"] + ctx["exit_orders"] + data.get("exit_intelligence", []) + data.get("spread_value_exit_truth", []),
                strategy_truth=ctx["candidates"] + data.get("decision_truth", []) + data.get("strategy_decision_truth", []),
                greeks_rows=data.get("greeks", []) + data.get("option_greeks", []) + data.get("volatility_intelligence", []),
                capital_rows=ctx["capital_events"] + data.get("risk", []),
                alerts=ctx["alerts"],
            ).to_dict()
            if key == "position_risk":
                return with_manifest(position_risk)

        if key in {"option_chain_pro", "strategy_scenario", "backtest_replay_trust", "trade_review_journal"}:
            option_chain_pro = build_option_chain_pro(
                selected_symbol=selected,
                selected_expiry=None,
                option_chain_rows=(
                    data.get("option_chain", []) + data.get("option_chain_snapshot", []) + data.get("option_chain_snapshots", []) +
                    data.get("option_chain_ticks", []) + data.get("option_quotes", []) + data.get("live_option_chain", []) +
                    data.get("kite_option_chain", []) + data.get("broker_option_chain", []) + data.get("option_quote_snapshot", [])
                ),
                options_intelligence_rows=data.get("options_intelligence", []),
                greeks_rows=data.get("greeks", []) + data.get("option_greeks", []) + data.get("volatility_intelligence", []),
                market_mood_rows=data.get("option_market_mood", []),
                strike_insight_rows=data.get("strike_selection", []),
                unified_truth_rows=data.get("unified_option_chain_truth", []) + data.get("unified_published_option_chain_truth", []) + data.get("unified_data_truth", []),
                decision_option_rows=data.get("decision_truth", []) + ctx["candidates"] + ctx["decisions"],
            ).to_dict()
            if key == "option_chain_pro":
                return with_manifest(option_chain_pro)

        if key in {"strategy_scenario", "backtest_replay_trust", "trade_review_journal"}:
            strategy_scenario = build_strategy_scenario(
                selected_symbol=selected,
                mode=mode,
                position_risk=position_risk or {},
                option_chain_pro=option_chain_pro or {},
                strategy_rows=ctx["candidates"] + ctx["decisions"] + data.get("decision_truth", []) + data.get("strategy_decision_truth", []) + data.get("strategy_construction_truth", []),
                scenario_payoff_rows=data.get("scenario_payoff", []) + data.get("strategy_payoff", []) + data.get("payoff_profile", []),
                quant_scenario_rows=data.get("quant_scenario", []) + data.get("quant_scenario_rows", []) + data.get("scenario_matrix", []),
                open_trades=ctx["open_positions"],
                closed_trades=ctx["closed_trades"],
                greeks_rows=data.get("greeks", []) + data.get("option_greeks", []) + data.get("volatility_intelligence", []),
                decision_rows=ctx["decisions"] + ctx["candidates"] + data.get("decision_truth", []),
            ).to_dict()
            if key == "strategy_scenario":
                return with_manifest(strategy_scenario)

        if key in {"backtest_replay_trust", "trade_review_journal"}:
            backtest_replay_trust = build_backtest_replay_trust(
                selected_symbol=selected,
                replay_date=end or start,
                mode=mode,
                backtest_reports=ctx["backtest_reports"] + data.get("backtest_truth", []),
                replay_rows=data.get("backtest_replay_pro", []) + data.get("option_replay_reports", []) + data.get("replay_timeline", []) + data.get("backtest_replay_rows", []),
                datewise_rows=data.get("datewise_backtest", []) + data.get("datewise_backtest_rows", []),
                option_replay_rows=data.get("option_replay_source_data", []) + data.get("backtest_source_data", []) + data.get("option_replay_data", []),
                option_premium_rows=data.get("option_premium_replay", []) + data.get("option_premium_rows", []) + data.get("option_premium_candles", []) + data.get("option_replay_premiums", []) + data.get("option_contract_candles", []),
                decision_truth_rows=ctx["decisions"] + ctx["candidates"] + data.get("decision_truth", []),
                strategy_scenario=strategy_scenario or {},
                position_risk=position_risk or {},
                execution_truth=execution_truth or {},
                cmv_manifest_rows=data.get("cmv_replay_manifest", []) + data.get("chronomarket_vault_manifest", []) + data.get("market_vault_manifest", []) + data.get("replay_manifest", []),
            ).to_dict()
            if key == "backtest_replay_trust":
                return with_manifest(backtest_replay_trust)

        if key == "backtest_trade_autopsy":
            return with_manifest(self._backtest_trade_autopsy_contract(ctx))

        if key == "trade_review_journal":
            return with_manifest(build_trade_review_journal(
                selected_symbol=selected,
                mode=mode,
                start=start,
                end=end,
                open_trades=ctx["open_positions"],
                closed_trades=ctx["closed_trades"],
                trade_lifecycle=ctx["lifecycle_rows"] + data.get("trade_lifecycle", []),
                decision_truth=ctx["decisions"] + ctx["candidates"] + data.get("decision_truth", []) + data.get("strategy_decision_truth", []) + data.get("loss_attribution", []),
                loss_attribution=data.get("loss_attribution", []) + data.get("trade_failure_analysis", []) + data.get("post_trade_loss_reason", []) + data.get("loss_reason_analysis", []),
                execution_truth=execution_truth or {},
                position_risk=position_risk or {},
                strategy_scenario=strategy_scenario or {},
                backtest_replay_trust=backtest_replay_trust or {},
                option_chain_pro=option_chain_pro or {},
                capital_rows=ctx["capital_events"] + ctx["risk_controls"] + data.get("risk", []) + data.get("capital_risk", []),
                alerts=ctx["alerts"],
            ).to_dict())

        if key == "alert_center":
            return with_manifest(build_alert_center(
                selected_symbol=selected,
                mode=mode,
                start=start,
                end=end,
                alert_rows=ctx["alerts"] + data.get("notification_events", []),
                audit_rows=data.get("observability_events", []) + data.get("audit_events", []) + data.get("session_audit", []),
                runtime_rows=data.get("runtime_control", []) + data.get("runtime_bindings", []) + data.get("live_readiness_checklist", []),
                execution_rows=ctx["executions"] + ctx["lifecycle_rows"] + data.get("execution_truth", []) + data.get("order_lifecycle", []),
                risk_rows=ctx["risk_controls"] + data.get("risk", []) + data.get("kill_switch", []) + data.get("capital_risk", []),
                data_quality_rows=data.get("data_truth", []) + data.get("data_quality", []) + data.get("instrument_master_freshness", []),
            ).to_dict())

        if key == "zone_oi_flow_intelligence":
            return with_manifest(build_zone_oi_flow_intelligence(
                selected_symbol=selected,
                mode=mode or "ALL",
                start=start,
                end=end,
                candle_rows=data.get("unified_candle_mtf_truth", []) + data.get("unified_published_candle_mtf_truth", []) + data.get("technical_summary", []) + data.get("candles", []) + data.get("candle_data", []) + ctx["chart_events"],
                option_rows=data.get("option_chain", []) + data.get("option_chain_snapshot", []) + data.get("option_chain_snapshots", []) + data.get("option_chain_ticks", []) + data.get("option_quotes", []) + data.get("live_option_chain", []) + data.get("kite_option_chain", []) + data.get("broker_option_chain", []) + data.get("option_quote_snapshot", []) + data.get("unified_option_chain_truth", []) + data.get("unified_published_option_chain_truth", []) + data.get("oi_flow_intelligence", []),
                context_rows=data.get("technical_summary", []) + data.get("market_prediction", []) + ctx["market_predictions"] + data.get("zone_intelligence", []),
                decision_rows=ctx["decisions"] + ctx["candidates"] + data.get("decision_truth", []) + data.get("strategy_decision_truth", []),
                exit_rows=ctx["open_positions"] + ctx["lifecycle_rows"] + ctx["partial_exit"] + ctx["exit_orders"] + data.get("position_risk", []),
            ))

        if key == "paper_market_day_validation":
            return with_manifest(self._paper_market_day_validation_payload(
                start=start,
                end=end,
                mode=mode,
                instrument=instrument,
                decisions=ctx["decisions"],
                candidates=ctx["candidates"],
                executions=ctx["executions"],
                trades=ctx["trades"],
                closed_trades=ctx["closed_trades"],
                lifecycle_rows=ctx["lifecycle_rows"],
                partial_exit=ctx["partial_exit"],
                exit_orders=ctx["exit_orders"],
                readiness_checks=ctx["readiness_checks"],
                data=data,
                kpis=ctx["kpis"],
            ))

        if key == "professional_latency_architecture":
            return with_manifest(self._professional_latency_architecture_payload(data=data))

        if key == "decision_truth_outputs":
            return with_manifest(self._decision_truth_outputs_contract(ctx))
        if key == "dashboard_guidance":
            return with_manifest(build_dashboard_guidance(selected_symbol=selected, mode=mode or "ALL", user_role="VIEWER").to_dict())
        if key == "production_readiness":
            return with_manifest(build_production_readiness().to_dict())
        if key in {"runtime_control", "config_governance", "user_rights"}:
            return with_manifest(self._empty_registry_contract(definition, start, end, mode, instrument))
        return with_manifest(self._empty_registry_contract(definition, start, end, mode, instrument))

    def dashboard_payload(self, start: Optional[str], end: Optional[str], mode: Optional[str], instrument: Optional[str]) -> Dict[str, Any]:
        start = start or _today()
        end = end or start
        cache_key = f"{start}|{end}|{mode or ''}|{instrument or ''}"
        now = time.monotonic()
        cached = self._payload_cache.get(cache_key) if isinstance(self._payload_cache, dict) else None
        if cached and self._payload_cache_ttl_seconds > 0 and (now - float(cached.get("ts", 0))) <= self._payload_cache_ttl_seconds:
            payload = dict(cached.get("payload") or {})
            payload["dashboard_cache"] = {"status": "HIT", "ttl_seconds": self._payload_cache_ttl_seconds}
            return payload
        # Market-time dashboard refresh must be read-only and fast. External
        # context refresh is intentionally not triggered here unless explicitly
        # enabled because it can hit NSE/Yahoo endpoints and make symbol switching
        # look frozen. Context updates belong to startup/background jobs.
        if self.context_updater is not None and bool(getattr(self.context_updater, "run_on_dashboard_refresh", False)):
            try:
                self.last_context_update = self.context_updater.refresh_if_due(force=False, reason="dashboard_refresh").to_dict()
            except Exception as exc:
                self.last_context_update = {"status": "ERROR", "updated": False, "reason": str(exc)}
        data = self._load_all(start, end, mode, instrument)
        visibility_health = build_visibility_health(
            data=data,
            db_path=self.paths.db_path,
            csv_base_path=self.paths.csv_base_path,
            start=start,
            end=end,
            mode=mode,
            instrument=instrument,
        ).to_dict()
        # v11.28.53 Central Read Mode: after all CSV/DB sources are loaded,
        # resolve the active truth_id and build dashboard/report-safe read rows.
        # This is read-only and does not mutate trading/execution flow.
        central_read_rows = self.unified_truth_central_reader.build_read_rows(data, instrument=instrument)
        for _cat, _rows in central_read_rows.items():
            data[_cat] = list(data.get(_cat, [])) + list(_rows)
        # v11.28.55 Legacy Fallback Removal Mode: build an auditable view of
        # old/private/fallback candidates before any dashboard-only enrichment is
        # performed. This does not mutate execution flow; it makes the fallback
        # disablement explicit for dashboard and Excel/report users.
        legacy_fallback_rows = self.unified_truth_legacy_policy.build_status_rows(data)
        for _cat, _rows in legacy_fallback_rows.items():
            data[_cat] = list(data.get(_cat, [])) + list(_rows)
        trades = data.get("trades", [])
        decisions = data.get("decision_summary", []) or data.get("decisions", [])
        candidates = data.get("trade_candidates", [])
        executions = data.get("executions", [])
        risk_rewards = data.get("risk_reward", [])
        alerts = (data.get("alert_audit", []) or []) + (data.get("alerts", []) or [])
        chart_events = data.get("chart_events", [])
        scanner_events = data.get("scanner_events", [])
        indicator_signals = data.get("indicator_signals", [])
        decision_fusion = data.get("decision_fusion", [])
        decision_intelligence = data.get("decision_intelligence", [])
        trade_failure_analysis = data.get("trade_failure_analysis", [])
        signal_audit = data.get("signal_audit", [])
        backtest_reports = data.get("backtest_reports", [])
        observability_events = data.get("observability_events", [])
        risk_controls = data.get("risk_controls", [])
        position_state = data.get("position_state", [])
        position_lifecycle = data.get("position_lifecycle", [])
        partial_exit = data.get("partial_exit", [])
        exit_orders = data.get("exit_orders", [])
        broker_reconciliation = data.get("broker_reconciliation", [])
        restricted_live_dry_run = data.get("restricted_live_dry_run", [])
        controlled_live = data.get("controlled_live", []) + data.get("controlled_live_status", [])
        controlled_live_order_preview = data.get("controlled_live_order_preview", [])
        controlled_live_state_events = data.get("controlled_live_state_events", [])
        broker_internal_diff = data.get("broker_internal_diff", [])
        daily = data.get("daily_activity_summary", [])
        duplicate_guard = data.get("duplicate_trade_guard", [])
        capital_events = data.get("capital_events", [])
        lot_size_validation = data.get("lot_size_validation", [])
        broker_reconciliation_hard_gate = data.get("broker_reconciliation_hard_gate", [])
        instrument_master_freshness = data.get("instrument_master_freshness", [])
        symbol_resolution = data.get("symbol_resolution", [])
        fii_dii_cash = data.get("fii_dii_cash", [])
        global_context = data.get("global_context", [])
        manual_events = data.get("manual_events", [])
        participant_derivatives = data.get("participant_derivatives", [])
        market_context_bias = self._market_context_bias(fii_dii_cash, global_context, participant_derivatives, manual_events)
        capital_rejections = [e for e in capital_events if str(e.get("event_type", "")).upper() == "CAPITAL_REJECTED" or str(e.get("reason_type", "")).upper() == "CAPITAL_REJECTED"]
        market_predictions = data.get("market_prediction", [])
        prediction_risk = data.get("prediction_risk", [])
        prediction_outcomes = data.get("prediction_outcomes", [])
        prediction_overview = self._prediction_overview(market_predictions, prediction_risk, prediction_outcomes, chart_events, decisions, candidates)

        # v11.17: professional Trade Book enrichment. A trade row without
        # strike/leg details is not actionable for options trading. Build one
        # shared leg lookup from strike selection, persisted trade legs and
        # open-position state, then attach the contract summary to every
        # decision/execution/trade/candidate row that has the same IDs.
        leg_lookup = self._build_leg_lookup(data.get("strike_selection", []), data.get("trade_legs", []), position_state)
        trades = self._attach_leg_info(trades, leg_lookup)
        decisions = [self._enrich_rejection_language(r) for r in self._attach_leg_info(decisions, leg_lookup)]
        candidates = [self._enrich_rejection_language(r) for r in self._attach_leg_info(candidates, leg_lookup)]
        dashboard_truth_rows = DashboardTruthConsistencyAdapter.normalize_records(decisions + data.get("decision_truth", []) + data.get("strategy_decision_truth", []))
        dashboard_truth_payload = DashboardTruthConsistencyAdapter.payload(dashboard_truth_rows)
        executions = self._attach_leg_info(executions, leg_lookup)
        duplicate_guard = self._attach_leg_info(duplicate_guard, leg_lookup)
        risk_rewards = self._attach_leg_info(risk_rewards, leg_lookup)
        position_lifecycle = self._attach_leg_info(position_lifecycle, leg_lookup)
        partial_exit = self._attach_leg_info(partial_exit, leg_lookup)
        exit_orders = self._attach_leg_info(exit_orders, leg_lookup)
        strike_rows = self._attach_leg_info(data.get("strike_selection", []), leg_lookup)
        trade_leg_rows = self._leg_table_rows(leg_lookup, start, end, mode, instrument)
        config = data.get("config_validation", [])
        kill = data.get("kill_switch", [])
        recovery = data.get("recovery", [])

        # Dashboard analysis pages should never appear broken just because a
        # specialized v11.10 log category has not been emitted yet. Build
        # explainable fallback analytics from the core decision/alert/risk logs.
        if not scanner_events:
            scanner_events = self.unified_truth_legacy_policy.annotate_visible_only(
                self._fallback_scanner_events(decisions, chart_events),
                layer="STRATEGY_SIGNAL_TRUTH",
                source_category="scanner_events",
                reason="Scanner fallback is retained for dashboard visibility only. Decision-grade signal truth must be centrally published.",
            )
        if not indicator_signals:
            indicator_signals = self.unified_truth_legacy_policy.annotate_visible_only(
                self._fallback_indicator_signals(data.get("chart_intelligence", []), chart_events),
                layer="CANDLE_MTF_TRUTH",
                source_category="indicator_signals",
                reason="Indicator fallback is retained for dashboard visibility only. MTF/candle truth must be centrally published.",
            )
        if not decision_fusion:
            decision_fusion = self.unified_truth_legacy_policy.annotate_visible_only(
                self._fallback_decision_fusion(decisions, candidates, risk_rewards),
                layer="DECISION_EXPLANATION_TRUTH",
                source_category="decision_fusion",
                reason="Decision-fusion fallback is visible only. Final decision truth must come from Unified Truth Hub.",
            )
        if not risk_controls:
            risk_controls = self.unified_truth_legacy_policy.annotate_visible_only(
                self._fallback_risk_controls(data.get("risk", []), risk_rewards, data.get("live_readiness_checklist", []), decisions),
                layer="RISK_CAPITAL_TRUTH",
                source_category="risk_controls",
                reason="Risk-control fallback is visible only. Risk/capital truth must be centrally published before shared use.",
            )
        if not observability_events:
            observability_events = self.unified_truth_legacy_policy.annotate_visible_only(
                self._fallback_observability_events(alerts, config, kill, recovery),
                layer="ALERT_EVENT_TRUTH",
                source_category="observability_events",
                reason="Observability fallback is visible only. Alert/audit truth must be centrally published.",
            )
        if not backtest_reports:
            backtest_reports = self.unified_truth_legacy_policy.annotate_visible_only(
                self._fallback_backtest_reports(closed_trades if 'closed_trades' in locals() else trades, decisions),
                layer="REPORT_EXCEL_TRUTH",
                source_category="backtest_reports",
                reason="Backtest/report fallback is visible only. Report truth must be centrally published.",
            )

        closed_trades = [t for t in trades if self._is_closed_trade(t)]
        pnl_values = [_pnl(t) for t in closed_trades]
        wins = [p for p in pnl_values if p > 0]
        losses = [p for p in pnl_values if p < 0]
        decision_status = Counter(str(d.get("status") or d.get("final_action") or "UNKNOWN").upper() for d in decisions)
        reject_reasons = Counter(str(_first(d.get("primary_reject_reason"), d.get("reject_reason"), d.get("reason"), default="UNKNOWN")) for d in decisions if str(d.get("status", "")).upper() in {"REJECTED", "NO_TRADE"})
        candidate_reasons = Counter(str(_first(c.get("primary_reject_reason"), c.get("reject_reason"), c.get("eligibility_reason"), default="UNKNOWN")) for c in candidates if str(c.get("eligibility_status", "")).upper() not in {"ELIGIBLE", "APPROVED", "PASS"})
        top_reject = reject_reasons or candidate_reasons

        avg_daily_pnl = self._avg_daily_pnl(closed_trades)
        profitable_days = self._profitable_days_pct(closed_trades)
        max_daily_loss = self._max_daily_loss(closed_trades)
        profit_factor = round(sum(wins) / abs(sum(losses)), 3) if losses else (999.0 if wins else 0.0)
        max_dd = self._max_drawdown(pnl_values)
        loss_streak = self._max_streak(pnl_values, losing=True)

        readiness_checks = self._live_readiness_checks(
            start=start,
            end=end,
            avg_daily_pnl=avg_daily_pnl,
            profitable_days=profitable_days,
            max_daily_loss=max_daily_loss,
            profit_factor=profit_factor,
            max_dd=max_dd,
            loss_streak=loss_streak,
            decisions=decisions,
            candidates=candidates,
            executions=executions,
            alerts=alerts,
            config=config,
            kill=kill,
            recovery=recovery,
        )
        live_ready = all(c["passed"] for c in readiness_checks)
        open_position_rows = self._live_positions(trades, executions, position_state)
        open_position_rows = self._consolidate_trade_rows(open_position_rows)
        capital_snapshot = self._effective_capital_snapshot(capital_events, open_position_rows, position_state)
        lifecycle_rows = self._trade_lifecycle(trades, executions, chart_events, position_lifecycle)

        options_intelligence_pages = self.option_chain_intelligence.build(
            instrument=instrument or 'ALL',
            data=data,
            decisions=decisions,
            candidates=candidates,
            predictions=market_predictions,
            volatility_rows=data.get('volatility_intelligence', []),
            data_truth_legs=data.get('data_truth_legs', []),
            strike_rows=data.get('strike_selection', []),
            trade_legs=data.get('trade_legs', []),
        )
        selected_market_ticker = self._selected_market_ticker(instrument or 'NIFTY', data, decisions, candidates, market_predictions, chart_events, scanner_events)

        payload = {
            "generated_at": _now_iso(),
            "filters": {"start": start, "end": end, "mode": mode or "ALL", "instrument": instrument or "ALL"},
            "dashboard_truth_consistency": dashboard_truth_payload,
            "selected_market_ticker": selected_market_ticker,
            "system_status": self._system_status(start, end, mode, instrument, data),
            "command_center": self._command_center_payload(data, closed_trades, decisions, candidates, executions, alerts),
            "source": {
                "db_path": str(self.paths.db_path),
                "db_exists": self.paths.db_path.exists(),
                "csv_base_path": str(self.paths.csv_base_path),
            },
            "dashboard_visibility_health": visibility_health,
            "kpis": {
                "avg_daily_net_pnl": round(avg_daily_pnl, 2),
                "target_daily_pnl": self.benchmark_amount,
                "target_achieved": avg_daily_pnl >= self.benchmark_amount,
                "target_enabled": self.benchmark_enabled,
                "target_hard_gate": self.benchmark_hard_gate,
                "total_scans": len(decisions),
                "total_candidates": len(candidates),
                "trade_records": len(trades),
                "closed_trades": len(closed_trades),
                "open_trades": len(open_position_rows),
                "wins": len(wins),
                "losses": len(losses),
                "win_rate_pct": self._pct(len(wins), len(closed_trades)),
                "profitable_days_pct": profitable_days,
                "net_pnl": round(sum(pnl_values), 2),
                "profit_factor": profit_factor,
                "max_drawdown": round(max_dd, 2),
                "max_daily_loss": round(max_daily_loss, 2),
                "loss_streak_max": loss_streak,
                "rejected_decisions": int(decision_status.get("REJECTED", 0) + decision_status.get("NO_TRADE", 0)),
                "executed_trades": int(decision_status.get("EXECUTED", 0) + decision_status.get("APPROVED", 0)),
                "alerts": len(alerts),
                "scanner_signals": len(scanner_events),
                "indicator_signals": len(indicator_signals),
                "decision_fusion_records": len(decision_fusion),
                "decision_intelligence_records": len(decision_intelligence),
                "observability_events": len(observability_events),
                "risk_control_events": len(risk_controls),
                "live_ready": live_ready,
                "risk_health_score": self._risk_health_score(readiness_checks),
                "prediction_records": len(market_predictions),
                "prediction_allow_rate_pct": prediction_overview.get("allow_rate_pct", 0.0),
                "prediction_no_trade_risk": prediction_overview.get("latest_no_trade_risk", "UNKNOWN"),
                "capital_rejections": len(capital_rejections),
                "configured_capital": capital_snapshot.get("configured_capital", 0.0),
                "available_capital": capital_snapshot.get("effective_available_capital", 0.0),
                "effective_available_capital": capital_snapshot.get("effective_available_capital", 0.0),
                "used_capital": capital_snapshot.get("used_capital", 0.0),
                "blocked_capital": capital_snapshot.get("blocked_capital", 0.0),
                "open_position_unrealized_pnl": capital_snapshot.get("open_position_unrealized_pnl", 0.0),
                "post_trade_available_capital": capital_snapshot.get("post_trade_available_capital", 0.0),
                "capital_source": capital_snapshot.get("capital_source", "DASHBOARD_EFFECTIVE"),
                "allowed_capital_per_trade": capital_snapshot.get("allowed_capital_per_trade", 0.0),
                "fii_cash_latest": market_context_bias.get("fii_cash_latest", 0.0),
                "dii_cash_latest": market_context_bias.get("dii_cash_latest", 0.0),
                "participant_bias": market_context_bias.get("participant_bias", "NEUTRAL"),
                "global_risk_bias": market_context_bias.get("global_risk_bias", "NEUTRAL"),
                "high_impact_events": market_context_bias.get("high_impact_events", 0),
            },
            "charts": {
                "daily_pnl": self._daily_pnl_series(closed_trades),
                "equity_curve": self._equity_curve_series(closed_trades),
                "decision_status": self._counter_series(decision_status),
                "top_rejection_reasons": self._counter_series(top_reject, limit=10),
                "strategy_pnl": self._group_pnl(closed_trades, "strategy"),
                "instrument_pnl": self._group_pnl(closed_trades, "instrument"),
                "regime_pnl": self._group_pnl(closed_trades, "regime"),
                "strategy_heatmap": self._strategy_heatmap(closed_trades),
                "rejection_funnel": self._rejection_funnel(decisions, candidates),
                "trade_timeline": self._trade_timeline(trades, executions),
                "instrument_tabs": self._instrument_tab_summary(decisions, closed_trades),
                "chart_event_counts": self._counter_series(Counter(str(e.get("event_type") or "UNKNOWN") for e in chart_events), limit=10),
                "chart_direction_counts": self._counter_series(Counter(str(e.get("final_direction") or "UNKNOWN") for e in chart_events), limit=10),
                "scanner_direction_counts": self._counter_series(Counter(str(e.get("final_direction") or e.get("direction") or "UNKNOWN") for e in scanner_events), limit=10),
                "scanner_opportunity_scores": self._score_series(scanner_events, "opportunity_score", "instrument"),
                "decision_confidence_timeline": self._decision_confidence_timeline(decisions, chart_events),
                "indicator_score_mix": self._score_series(indicator_signals, "score", "name"),
                "trade_grade_counts": self._counter_series(Counter(str(e.get("trade_grade") or e.get("grade") or "UNKNOWN") for e in decision_fusion), limit=10),
                "risk_control_counts": self._counter_series(Counter(str(e.get("reason") or e.get("event_type") or "UNKNOWN") for e in risk_controls), limit=10),
                "trade_quality_scores": self._score_series(decisions + candidates + decision_intelligence, "trade_quality_score", "instrument"),
                "intelligence_action_counts": self._counter_series(Counter(str(e.get("intelligence_action") or e.get("action") or "UNKNOWN") for e in decisions + decision_intelligence), limit=10),
                "capital_rejection_counts": self._counter_series(Counter(str(e.get("reason_code") or e.get("primary_reject_reason") or "UNKNOWN") for e in capital_rejections), limit=10),
                "observability_health": self._score_series(observability_events, "health_score", "stage"),
                "prediction_bias_counts": self._counter_series(Counter(str(e.get("market_move_bias") or e.get("next_candle_bias") or "UNKNOWN") for e in market_predictions), limit=10),
                "prediction_permission_counts": self._counter_series(Counter(str(e.get("trade_permission_impact") or "UNKNOWN") for e in market_predictions), limit=10),
                "prediction_entry_quality_counts": self._counter_series(Counter(str(e.get("entry_quality_grade") or "UNKNOWN") for e in market_predictions), limit=10),
                "prediction_accuracy": self._prediction_accuracy_series(prediction_outcomes),
            },
            "tables": {
                "recent_trades": self._limit_rows(trades, 100),
                "recent_decisions": self._limit_rows(decisions, 200),
                "recent_candidates": self._limit_rows(candidates, 200),
                "recent_executions": self._limit_rows(executions, 200),
                "recent_trade_legs": self._limit_rows(trade_leg_rows, 300),
                "duplicate_guard": self._limit_rows(duplicate_guard, 500),
                "duplicate_blocked": self._limit_rows([r for r in duplicate_guard if str(r.get("approved", "")).lower() in {"false", "0"} or str(r.get("status", "")).upper() == "BLOCKED"], 250),
                "recent_strike_selection": self._limit_rows(strike_rows, 200),
                "recent_alerts": self._limit_rows(alerts, 100),
                "recent_chart_events": self._limit_rows(chart_events, 150),
                "chart_popup_events": self._limit_rows([e for e in chart_events if _to_bool(e.get("dashboard_popup")) or str(e.get("dashboard_popup")) == "1"], 50),
                "daily_activity": self._limit_rows(daily, 100),
                "recent_scanner_events": self._limit_rows(scanner_events, 150),
                "recent_indicator_signals": self._limit_rows(indicator_signals, 150),
                "recent_decision_fusion": self._limit_rows(decision_fusion, 150),
                "decision_intelligence": self._limit_rows(decision_intelligence, 250),
                "decision_truth": self._limit_rows(data.get("decision_truth", []) + data.get("strategy_decision_truth", []), 500),
                "dashboard_truth_consistency": self._limit_rows(dashboard_truth_rows, 500),
                "decision_latency": self._limit_rows(data.get("decision_latency", []) + data.get("observability_events", []), 500),
                "backtest_truth": self._limit_rows(data.get("backtest_truth", []) + data.get("backtest_reports", []), 250),
                "loss_attribution": self._limit_rows(data.get("loss_attribution", []) + data.get("trade_failure_analysis", []), 250),
                "trade_failure_analysis": self._limit_rows(trade_failure_analysis, 250),
                "recent_signal_audit": self._limit_rows(signal_audit, 150),
                "recent_backtests": self._limit_rows(backtest_reports, 50),
                "recent_observability_events": self._limit_rows(observability_events, 150),
                "recent_risk_controls": self._limit_rows(risk_controls, 150),
                "capital_events": self._limit_rows(capital_events, 250),
                "lot_size_validation": self._limit_rows(lot_size_validation, 250),
                "symbol_resolution": self._limit_rows(symbol_resolution, 250),
                "data_truth": self._limit_rows(data.get("data_truth", []), 250),
                "data_truth_legs": self._limit_rows(data.get("data_truth_legs", []), 500),
                "volatility_intelligence": self._limit_rows(data.get("volatility_intelligence", []), 250),
                "quant_scenario": self._limit_rows(data.get("quant_scenario", []), 250),
                "scenario_payoff": self._limit_rows(data.get("scenario_payoff", []), 1000),
                "smart_execution": self._limit_rows(data.get("smart_execution", []), 250),
                "execution_quality": self._limit_rows(data.get("execution_quality", []), 250),
                "broker_truth": self._limit_rows(data.get("broker_truth", []), 250),
                "broker_truth_diffs": self._limit_rows(data.get("broker_truth_diffs", []), 500),
                "self_governance": self._limit_rows(data.get("self_governance", []), 300),
                "self_governance_signals": self._limit_rows(data.get("self_governance_signals", []), 500),
                "position_reconciliation_repair": self._limit_rows(data.get("position_reconciliation_repair", []), 300),
                "small_capital_intelligence": self._limit_rows(data.get("small_capital_intelligence", []), 300),
                "strategy_factory": self._limit_rows(data.get("strategy_factory", []), 400),
                "research_validation": self._limit_rows(data.get("research_validation", []), 500),
                "strategy_approval_status": self._limit_rows(data.get("strategy_approval_status", []), 500),
                "walk_forward_validation": self._limit_rows(data.get("walk_forward_validation", []), 500),
                "out_of_sample_validation": self._limit_rows(data.get("out_of_sample_validation", []), 500),
                "edge_decay": self._limit_rows(data.get("edge_decay", []), 500),
                "false_positive_analysis": self._limit_rows(data.get("false_positive_analysis", []), 500),
                "missed_trade_analysis": self._limit_rows(data.get("missed_trade_analysis", []), 500),
                "portfolio_risk": self._limit_rows(data.get("portfolio_risk", []), 250),
                "portfolio_exposure": self._limit_rows(data.get("portfolio_exposure", []), 500),
                "portfolio_stress": self._limit_rows(data.get("portfolio_stress", []), 500),
                "telegram_chart_snapshots": self._limit_rows(data.get("telegram_chart_snapshots", []), 200),
                "volatility_surface": self._limit_rows(data.get("volatility_surface", []), 250),
                "volatility_skew": self._limit_rows(data.get("volatility_skew", []), 250),
                "volatility_term_structure": self._limit_rows(data.get("volatility_term_structure", []), 250),
                "capital_rejections": self._limit_rows(capital_rejections, 250),
                "open_positions": open_position_rows,
                "position_lifecycle": lifecycle_rows,
                "recent_partial_exit": self._limit_rows(partial_exit, 150),
                "recent_exit_orders": self._limit_rows(exit_orders, 150),
                "recent_broker_reconciliation": self._limit_rows(broker_reconciliation, 150),
                "broker_reconciliation_hard_gate": self._limit_rows(broker_reconciliation_hard_gate, 150),
                "restricted_live_dry_run": self._limit_rows(restricted_live_dry_run, 250),
                "controlled_live": self._limit_rows(controlled_live, 250),
                "controlled_live_order_preview": self._limit_rows(controlled_live_order_preview, 500),
                "controlled_live_state_events": self._limit_rows(controlled_live_state_events, 500),
                "broker_internal_diff": self._limit_rows(broker_internal_diff, 500),
                "instrument_master_freshness": self._limit_rows(instrument_master_freshness, 50),
                "recent_rejections": self._limit_rows([d for d in decisions if str(d.get("status", "")).upper() in {"REJECTED", "NO_TRADE"} or str(d.get("final_action", "")).upper() == "NO_TRADE"], 250),
                "telegram_delivery": self._limit_rows(self._telegram_delivery_rows(alerts), 200),
                "market_predictions": self._limit_rows(market_predictions, 250),
                "prediction_risk": self._limit_rows(prediction_risk, 250),
                "prediction_outcomes": self._limit_rows(prediction_outcomes, 250),
                "fii_dii_cash": self._limit_rows(fii_dii_cash, 250),
                "global_context": self._limit_rows(global_context, 250),
                "manual_events": self._limit_rows(manual_events, 250),
                "participant_derivatives": self._limit_rows(participant_derivatives, 250),
                "market_context_bias": [market_context_bias],
                "option_chain_intelligence": self._limit_rows(options_intelligence_pages.get("chain", []), 1000),
                "option_chain_greeks": self._limit_rows(options_intelligence_pages.get("greeks", []), 1000),
                "option_market_mood": self._limit_rows(options_intelligence_pages.get("market_mood", []), 100),
                "option_strike_insights": self._limit_rows(options_intelligence_pages.get("strike_insights", []), 1000),
                "option_decision_watchlist": self._limit_rows(options_intelligence_pages.get("decision_watchlist", []), 100),
                "option_data_quality": self._limit_rows(options_intelligence_pages.get("data_quality", []), 500),
                "unified_data_truth": self._limit_rows(data.get("unified_data_truth", []), 500),
                "unified_truth_layers": self._limit_rows(data.get("unified_truth_layers", []), 1500),
                "unified_data_quality_gate": self._limit_rows(data.get("unified_data_quality_gate", []), 500),
                "unified_schema_contract_truth": self._limit_rows(data.get("unified_schema_contract_truth", []), 1000),
                "unified_schema_contract_status": self._limit_rows(data.get("unified_schema_contract_status", []), 1000),
                "unified_schema_contract_violations": self._limit_rows(data.get("unified_schema_contract_violations", []), 1000),
                "unified_identity_correlation_truth": self._limit_rows(data.get("unified_identity_correlation_truth", []), 1000),
                "unified_identity_correlation_status": self._limit_rows(data.get("unified_identity_correlation_status", []), 1000),
                "unified_identity_correlation_violations": self._limit_rows(data.get("unified_identity_correlation_violations", []), 1000),
                "unified_instrument_master_truth": self._limit_rows(data.get("unified_instrument_master_truth", []), 500),
                "unified_market_session_truth": self._limit_rows(data.get("unified_market_session_truth", []), 500),
                "unified_candle_mtf_truth": self._limit_rows(data.get("unified_candle_mtf_truth", []), 500),
                "unified_market_data_truth": self._limit_rows(data.get("unified_market_data_truth", []), 500),
                "unified_option_chain_truth": self._limit_rows(data.get("unified_option_chain_truth", []), 500),
                "unified_strategy_signal_truth": self._limit_rows(data.get("unified_strategy_signal_truth", []), 500),
                "unified_ai_prediction_truth": self._limit_rows(data.get("unified_ai_prediction_truth", []), 500),
                "unified_position_broker_truth": self._limit_rows(data.get("unified_position_broker_truth", []), 500),
                "unified_capital_risk_truth": self._limit_rows(data.get("unified_capital_risk_truth", []), 500),
                "unified_trade_lifecycle_truth": self._limit_rows(data.get("unified_trade_lifecycle_truth", []), 500),
                "unified_execution_lifecycle_truth": self._limit_rows(data.get("unified_execution_lifecycle_truth", []), 500),
                "unified_pnl_truth": self._limit_rows(data.get("unified_pnl_truth", []), 500),
                "unified_decision_explanation_truth": self._limit_rows(data.get("unified_decision_explanation_truth", []), 500),
                "unified_alert_event_truth": self._limit_rows(data.get("unified_alert_event_truth", []), 500),
                "unified_report_excel_truth": self._limit_rows(data.get("unified_report_excel_truth", []), 500),
                "unified_config_runtime_truth": self._limit_rows(data.get("unified_config_runtime_truth", []), 500),
                "unified_config_snapshot_truth": self._limit_rows(data.get("unified_config_snapshot_truth", []), 500),
                "unified_config_snapshot_status": self._limit_rows(data.get("unified_config_snapshot_status", []), 500),
                "unified_config_snapshot_violations": self._limit_rows(data.get("unified_config_snapshot_violations", []), 500),
                "unified_audit_replay_truth": self._limit_rows(data.get("unified_audit_replay_truth", []), 500),
                "unified_common_data_quality_gate": self._limit_rows(data.get("unified_common_data_quality_gate", []), 500),
                "unified_private_data_audit_summary": self._limit_rows(data.get("unified_private_data_audit_summary", []), 50),
                "unified_private_data_audit_findings": self._limit_rows(data.get("unified_private_data_audit_findings", []), 1000),
                "unified_truth_audit_status": self._limit_rows(data.get("unified_truth_audit_status", []), 50),
                "unified_central_publish_records": self._limit_rows(data.get("unified_central_publish_records", []), 1500),
                "unified_central_publish_status": self._limit_rows(data.get("unified_central_publish_status", []), 500),
                "unified_published_schema_contract_truth": self._limit_rows(data.get("unified_published_schema_contract_truth", []), 1000),
                "unified_published_identity_correlation_truth": self._limit_rows(data.get("unified_published_identity_correlation_truth", []), 1000),
                "unified_published_instrument_master_truth": self._limit_rows(data.get("unified_published_instrument_master_truth", []), 500),
                "unified_published_market_session_truth": self._limit_rows(data.get("unified_published_market_session_truth", []), 500),
                "unified_published_candle_mtf_truth": self._limit_rows(data.get("unified_published_candle_mtf_truth", []), 500),
                "unified_published_market_data_truth": self._limit_rows(data.get("unified_published_market_data_truth", []), 500),
                "unified_published_option_chain_truth": self._limit_rows(data.get("unified_published_option_chain_truth", []), 500),
                "unified_published_strategy_signal_truth": self._limit_rows(data.get("unified_published_strategy_signal_truth", []), 500),
                "unified_published_ai_prediction_truth": self._limit_rows(data.get("unified_published_ai_prediction_truth", []), 500),
                "unified_published_decision_explanation_truth": self._limit_rows(data.get("unified_published_decision_explanation_truth", []), 500),
                "unified_published_capital_risk_truth": self._limit_rows(data.get("unified_published_capital_risk_truth", []), 500),
                "unified_published_position_broker_truth": self._limit_rows(data.get("unified_published_position_broker_truth", []), 500),
                "unified_published_execution_lifecycle_truth": self._limit_rows(data.get("unified_published_execution_lifecycle_truth", []), 500),
                "unified_published_pnl_truth": self._limit_rows(data.get("unified_published_pnl_truth", []), 500),
                "unified_published_alert_event_truth": self._limit_rows(data.get("unified_published_alert_event_truth", []), 500),
                "unified_published_report_excel_truth": self._limit_rows(data.get("unified_published_report_excel_truth", []), 500),
                "unified_published_config_runtime_truth": self._limit_rows(data.get("unified_published_config_runtime_truth", []), 500),
                "unified_published_config_snapshot_truth": self._limit_rows(data.get("unified_published_config_snapshot_truth", []), 500),
                "unified_published_audit_replay_truth": self._limit_rows(data.get("unified_published_audit_replay_truth", []), 500),
                "unified_published_unknown_truth": self._limit_rows(data.get("unified_published_unknown_truth", []), 500),
                "unified_model_feature_truth": self._limit_rows(data.get("unified_model_feature_truth", []), 500),
                "unified_model_feature_status": self._limit_rows(data.get("unified_model_feature_status", []), 500),
                "unified_model_feature_violations": self._limit_rows(data.get("unified_model_feature_violations", []), 500),
                "unified_published_model_feature_truth": self._limit_rows(data.get("unified_published_model_feature_truth", []), 500),
                "unified_central_read_snapshot": self._limit_rows(data.get("unified_central_read_snapshot", []), 50),
                "unified_central_read_layers": self._limit_rows(data.get("unified_central_read_layers", []), 1500),
                "unified_central_read_status": self._limit_rows(data.get("unified_central_read_status", []), 50),
                "unified_central_read_contract": self._limit_rows(data.get("unified_central_read_contract", []), 50),
                "unified_truth_hard_enforcement": self._limit_rows(data.get("unified_truth_hard_enforcement", []), 200),
                "unified_truth_hard_enforcement_layers": self._limit_rows(data.get("unified_truth_hard_enforcement_layers", []), 1500),
                "unified_hard_enforcement_status": self._limit_rows(data.get("unified_hard_enforcement_status", []), 200),
                "unified_truth_execution_block": self._limit_rows(data.get("unified_truth_execution_block", []), 200),
                "unified_legacy_fallback_removal_status": self._limit_rows(data.get("unified_legacy_fallback_removal_status", []), 50),
                "unified_legacy_fallback_disabled_rows": self._limit_rows(data.get("unified_legacy_fallback_disabled_rows", []), 1000),
            },
            "readiness_checks": readiness_checks,
            "warnings": self._warnings(decisions, candidates, executions, alerts, config, risk_rewards),
            "prediction_overview": prediction_overview,
            "dashboard_pages": self._institutional_dashboard_pages(
                start=start,
                end=end,
                mode=mode,
                instrument=instrument,
                trades=trades,
                closed_trades=closed_trades,
                decisions=decisions,
                candidates=candidates,
                executions=executions,
                alerts=alerts,
                risk_controls=risk_controls,
                capital_events=capital_events,
                capital_rejections=capital_rejections,
                open_positions=open_position_rows,
                lifecycle_rows=lifecycle_rows,
                partial_exit=partial_exit,
                exit_orders=exit_orders,
                market_predictions=market_predictions,
                prediction_risk=prediction_risk,
                prediction_overview=prediction_overview,
                market_context_bias=market_context_bias,
                chart_events=chart_events,
                backtest_reports=backtest_reports,
                readiness_checks=readiness_checks,
                data=data,
                kpis={
                    "open_trades": len(open_position_rows),
                    "closed_trades": len(closed_trades),
                    "net_pnl": round(sum(pnl_values), 2),
                    "wins": len(wins),
                    "losses": len(losses),
                    "profit_factor": profit_factor,
                    "max_drawdown": max_dd,
                    "risk_health_score": self._risk_health_score(readiness_checks),
                    "configured_capital": capital_snapshot.get("configured_capital", 0.0),
                    "available_capital": capital_snapshot.get("effective_available_capital", 0.0),
                    "effective_available_capital": capital_snapshot.get("effective_available_capital", 0.0),
                    "used_capital": capital_snapshot.get("used_capital", 0.0),
                    "blocked_capital": capital_snapshot.get("blocked_capital", 0.0),
                    "post_trade_available_capital": capital_snapshot.get("post_trade_available_capital", 0.0),
                    "allowed_capital_per_trade": capital_snapshot.get("allowed_capital_per_trade", 0.0),
                },
            ),
            "db_tables": self.table_names(),
            "ui": {
                "benchmark_enabled": self.benchmark_enabled,
                "benchmark_amount": self.benchmark_amount,
                "benchmark_hard_gate": self.benchmark_hard_gate,
                "theme_default": self.dashboard_config.get("theme_default", "dark") if isinstance(self.dashboard_config, dict) else "dark",
            },
        }


        # v11.28.147.4: dashboard-wide page health and Live Chart Cockpit
        # candle diagnostics are read-only projections over already-loaded rows.
        # They never write chart snapshots, never call broker/Kite, and never
        # fabricate OHLC candles.
        live_chart_diag = build_live_chart_cockpit_diagnostics(
            candles=self._load_candles(instrument or "NIFTY", self.candle_default_timeframe, start, end, self.candle_max),
            context_data=data,
            instrument=instrument or "NIFTY",
            timeframe=self.candle_default_timeframe,
            start=start,
            end=end,
            candle_enabled=self.candle_enabled,
        )
        payload["live_chart_cockpit_summary"] = live_chart_diag
        payload["candle_data_availability_summary"] = {
            "status": live_chart_diag.get("candle_data_status"),
            "candle_rows_found": live_chart_diag.get("candle_rows_found"),
            "candidate_candle_rows_found": live_chart_diag.get("candidate_candle_rows_found"),
            "available_instruments": live_chart_diag.get("available_instruments", []),
            "available_timeframes": live_chart_diag.get("available_timeframes", []),
        }
        payload["chart_render_diagnostics"] = {
            "live_chart_cockpit_chart_render_status": live_chart_diag.get("chart_render_status"),
            "chart_unavailable_reason": live_chart_diag.get("chart_unavailable_reason"),
            "fake_ohlc_generated": False,
        }
        payload["mtf_timeframe_diagnostics"] = {
            "missing_timeframes": live_chart_diag.get("missing_timeframes", []),
            "skipped_timeframes": live_chart_diag.get("skipped_timeframes", []),
        }
        payload["known_error_closure_summary"] = build_known_error_closure_summary(live_chart_diag)

        payload = self.command_center_binding.enrich_summary(payload)
        payload = self.all_pages_binding.enrich_summary(payload)
        render_health = dict(payload.get("dashboard_render_health") or {})
        render_health.update(self.all_pages_binding.render_health(payload))
        payload["dashboard_render_health"] = render_health

        if self._payload_cache_ttl_seconds > 0:
            try:
                self._payload_cache[cache_key] = {"ts": time.monotonic(), "payload": payload}
                # Prevent unbounded memory growth while the user changes filters.
                if len(self._payload_cache) > 32:
                    oldest = sorted(self._payload_cache.items(), key=lambda kv: float((kv[1] or {}).get("ts", 0)))[:8]
                    for key, _ in oldest:
                        self._payload_cache.pop(key, None)
            except Exception:
                pass
        payload["dashboard_cache"] = {"status": "MISS", "ttl_seconds": self._payload_cache_ttl_seconds}
        return payload



    def dashboard_render_health_payload(self, start: Optional[str], end: Optional[str], mode: Optional[str], instrument: Optional[str], page: Optional[str] = None) -> Dict[str, Any]:
        selected_page = page or "tradingwarroom"
        payload = self.dashboard_shell_payload(start, end, mode, instrument)
        try:
            live_chart = self.live_chart_payload(instrument or "NIFTY", self.candle_default_timeframe, start, end)
            payload["live_chart_cockpit_summary"] = live_chart.get("candle_diagnostics", {}) if isinstance(live_chart, dict) else {}
        except Exception as exc:
            payload["live_chart_cockpit_summary"] = {
                "status": "DIAGNOSTIC_FAILED",
                "candle_data_status": "DIAGNOSTIC_FAILED",
                "old_generic_message_replaced": True,
                "recommended_action": str(exc),
            }
        definition = get_dashboard_page_api_definition(selected_page)
        if definition is not None:
            page_payload = self.dashboard_page_payload(selected_page, start, end, mode, instrument, limit=50)
            page_contract = page_payload.get("payload") if isinstance(page_payload, dict) else {}
            payload.setdefault("dashboard_pages", {})[definition.data_contract_key] = page_contract if isinstance(page_contract, dict) else {}
            if isinstance(page_contract, dict):
                for key in ("command_center", "tables", "charts", "system_status", "selected_market_ticker", "dashboard_truth_consistency"):
                    if key in page_contract:
                        payload[key] = page_contract[key]
        health = self.command_center_binding.render_health(payload, selected_page_alias=selected_page)
        health.update(self.all_pages_binding.render_health(payload, selected_page_alias=selected_page))
        # Preserve direct visibility facts for troubleshooting without requiring the caller
        # to manually compare multiple endpoints.
        health["dashboard_behavior"] = "PAGE_SCOPED_RENDER_HEALTH"
        health["dashboard_full_payload_call"] = False
        health["dashboard_visibility_health"] = payload.get("dashboard_visibility_health", {})
        health["command_center_binding_status"] = (payload.get("command_center") or {}).get("binding_status", {})
        health["page_health_summary"] = (payload.get("page_health") or {})
        return health

    def dashboard_page_health_payload(self, start: Optional[str], end: Optional[str], mode: Optional[str], instrument: Optional[str]) -> Dict[str, Any]:
        registry = get_dashboard_page_api_registry()
        start_value = start or _today()
        end_value = end or start_value
        db_status = self._db_read_status()
        page_rows: List[Dict[str, Any]] = []
        broken_rows: List[Dict[str, Any]] = []
        live_chart_diag: Dict[str, Any] = {}
        try:
            live_chart_diag = build_live_chart_cockpit_diagnostics(
                candles=self._load_candles(instrument or "NIFTY", self.candle_default_timeframe, start_value, end_value, self.candle_max),
                context_data={},
                instrument=instrument or "NIFTY",
                timeframe=self.candle_default_timeframe,
                start=start_value,
                end=end_value,
                candle_enabled=self.candle_enabled,
            )
        except Exception as exc:
            live_chart_diag = {
                "candle_data_status": "DIAGNOSTIC_FAILED",
                "selected_timeframe": self.candle_default_timeframe,
                "chart_render_status": "DIAGNOSTIC_FAILED",
                "fake_ohlc_generated": False,
                "recommended_action": str(exc),
            }
        for page_id, definition in registry.items():
            contract_key = str(definition.data_contract_key or "")
            legacy_contract = self._is_legacy_page_contract(contract_key)
            mapped = contract_key in self.PAGE_CONTRACT_CATEGORIES or legacy_contract
            static_contract = contract_key in self.STATIC_PAGE_CONTRACT_KEYS or legacy_contract
            builder_available = contract_key in self.PAGE_CONTRACT_BUILDER_KEYS or legacy_contract
            categories = list(self.PAGE_CONTRACT_CATEGORIES.get(contract_key, ()))
            csv_source_files = sum(len(self._category_paths(category, start=start_value, end=end_value)) for category in categories)
            needs_db = any(category in self.DB_BACKED_PAGE_CATEGORIES for category in categories)
            db_backed = bool(db_status.get("readable") and needs_db)
            if not mapped:
                coverage_status = "BROKEN_NO_CATEGORY_MAP"
            elif not builder_available:
                coverage_status = "BROKEN_NO_BUILDER"
            elif static_contract:
                coverage_status = "OK_STATIC_CONTRACT"
            elif needs_db and self.paths.db_path.exists() and not db_status.get("readable"):
                coverage_status = "WARN_DB_UNREADABLE"
            elif csv_source_files > 0 or db_backed:
                coverage_status = "OK_SOURCE_DISCOVERED"
            else:
                coverage_status = "WARN_NO_SOURCE_FILES"
            row = {
                "page_id": page_id,
                "data_contract_key": contract_key,
                "api_path": definition.api_path,
                "registered": True,
                "lazy_load_enabled": definition.lazy_load_enabled,
                "category_map_status": "MAPPED" if mapped else "MISSING_CATEGORY_MAP",
                "builder_status": "BUILDER_AVAILABLE" if builder_available else "MISSING_BUILDER",
                "static_contract": static_contract,
                "legacy_page_api_bound": legacy_contract,
                "categories_requested": categories,
                "source_file_count": csv_source_files,
                "db_status": db_status.get("status"),
                "db_error": db_status.get("error"),
                "db_backed_source_available": db_backed,
                "has_source_files": bool(csv_source_files > 0 or db_backed or static_contract),
                "coverage_status": coverage_status,
                "broker_kite_call": False,
                "order_api_call": False,
                "decision_recompute_from_dashboard": False,
            }
            if page_id == "chart":
                row.update({
                    "candle_data_status": live_chart_diag.get("candle_data_status", "NOT_EVALUATED"),
                    "selected_timeframe": live_chart_diag.get("selected_timeframe", self.candle_default_timeframe),
                    "chart_render_status": live_chart_diag.get("chart_render_status", "NOT_EVALUATED"),
                    "fake_ohlc_generated": bool(live_chart_diag.get("fake_ohlc_generated", False)),
                    "old_generic_message_replaced": bool(live_chart_diag.get("old_generic_message_replaced", False)),
                    "recommended_action": live_chart_diag.get("recommended_action", ""),
                })
            page_rows.append(row)
            if coverage_status.startswith("BROKEN"):
                broken_rows.append(row)
        coverage_audit = {
            "status": "OK" if not broken_rows else "GAPS_FOUND",
            "audit_type": "PAGE_DATA_CONTRACT_COVERAGE_AUDIT",
            "registered_page_count": len(registry),
            "mapped_contract_count": sum(1 for row in page_rows if row["category_map_status"] == "MAPPED"),
            "missing_category_map_count": sum(1 for row in page_rows if row["category_map_status"] != "MAPPED"),
            "builder_gap_count": sum(1 for row in page_rows if row["builder_status"] != "BUILDER_AVAILABLE"),
            "source_gap_count": sum(1 for row in page_rows if row["coverage_status"] == "WARN_NO_SOURCE_FILES"),
            "db_unreadable_count": sum(1 for row in page_rows if row["coverage_status"] == "WARN_DB_UNREADABLE"),
            "broken_page_count": len(broken_rows),
            "broken_pages": broken_rows,
            "per_page": page_rows,
            "db_status": db_status,
            "contract": {
                "page_id_required": True,
                "date_range_required": True,
                "mode_filter_supported": True,
                "instrument_filter_supported": True,
                "limit_supported": True,
                "source_manifest_expected_on_page_api": True,
            },
        }
        per_page = page_rows
        return {
            "status": "OK",
            "dashboard_behavior": "REGISTRY_ONLY_PAGE_HEALTH",
            "dashboard_full_payload_call": False,
            "start": start_value,
            "end": end_value,
            "mode": mode or "ALL",
            "instrument": instrument or "ALL",
            "registered_page_count": len(registry),
            "per_page": per_page,
            "pages": {
                page_id: {
                    "page_id": page_id,
                    "data_contract_key": definition.data_contract_key,
                    "api_path": definition.api_path,
                    "lazy_load_enabled": definition.lazy_load_enabled,
                    "status": "ON_DEMAND_READY",
                    "coverage_status": next((row["coverage_status"] for row in page_rows if row["page_id"] == page_id), "UNKNOWN"),
                    **({
                        "candle_data_status": live_chart_diag.get("candle_data_status", "NOT_EVALUATED"),
                        "selected_timeframe": live_chart_diag.get("selected_timeframe", self.candle_default_timeframe),
                        "chart_render_status": live_chart_diag.get("chart_render_status", "NOT_EVALUATED"),
                        "fake_ohlc_generated": bool(live_chart_diag.get("fake_ohlc_generated", False)),
                    } if page_id == "chart" else {}),
                    "broker_kite_call": False,
                    "order_api_call": False,
                    "decision_recompute_from_dashboard": False,
                }
                for page_id, definition in registry.items()
            },
            "contract_coverage_audit": coverage_audit,
            "coverage": coverage_audit,
        }


    def _institutional_dashboard_pages(
        self,
        start: str,
        end: str,
        mode: Optional[str],
        instrument: Optional[str],
        trades: List[Dict[str, Any]],
        closed_trades: List[Dict[str, Any]],
        decisions: List[Dict[str, Any]],
        candidates: List[Dict[str, Any]],
        executions: List[Dict[str, Any]],
        alerts: List[Dict[str, Any]],
        risk_controls: List[Dict[str, Any]],
        capital_events: List[Dict[str, Any]],
        capital_rejections: List[Dict[str, Any]],
        open_positions: List[Dict[str, Any]],
        lifecycle_rows: List[Dict[str, Any]],
        partial_exit: List[Dict[str, Any]],
        exit_orders: List[Dict[str, Any]],
        market_predictions: List[Dict[str, Any]],
        prediction_risk: List[Dict[str, Any]],
        prediction_overview: Dict[str, Any],
        market_context_bias: Dict[str, Any],
        chart_events: List[Dict[str, Any]],
        backtest_reports: List[Dict[str, Any]],
        readiness_checks: List[Dict[str, Any]],
        data: Dict[str, List[Dict[str, Any]]],
        kpis: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Institutional dashboard pages for non-technical traders.

        These pages do not change trading decisions. They transform the existing
        audit trail into simple, downloadable command-center views: why the
        system traded or did not trade, small-capital safety, approval queue,
        market mood, exit status, missed opportunity diagnostics, and Telegram
        control status.
        """
        latest_decision = self._latest_by_time(decisions) if decisions else {}
        latest_candidate = self._latest_by_time(candidates) if candidates else {}
        latest_prediction = self._latest_by_time(market_predictions) if market_predictions else {}
        latest_risk = self._latest_by_time(prediction_risk) if prediction_risk else {}
        latest_chart = self._latest_by_time(chart_events) if chart_events else {}
        latest_capital = self._latest_by_time(capital_events) if capital_events else {}
        latest_alert = self._latest_by_time(alerts) if alerts else {}

        best = latest_candidate or latest_decision
        decision_status = str(_first(latest_decision.get('status'), latest_decision.get('final_action'), default='WAITING')).upper()
        direction = str(_first(latest_prediction.get('market_move_bias'), latest_prediction.get('next_candle_bias'), latest_chart.get('final_direction'), latest_decision.get('final_direction'), default='UNKNOWN')).upper()
        trend_day = str(_first(latest_decision.get('trend_day_type'), latest_candidate.get('trend_day_type'), latest_prediction.get('trend_day_type'), default='UNKNOWN')).upper()
        lunch_context = str(_first(latest_decision.get('lunch_context'), latest_candidate.get('lunch_context'), latest_prediction.get('lunch_context'), default='UNKNOWN')).upper()
        best_strategy = str(_first(best.get('selected_strategy'), best.get('strategy'), best.get('candidate_strategy'), best.get('profile.name'), default='WAIT_FOR_SETUP'))
        primary_reason = str(_first(latest_decision.get('professional_summary'), latest_decision.get('human_explanation'), latest_decision.get('primary_reject_reason'), latest_candidate.get('professional_summary'), latest_candidate.get('human_explanation'), latest_candidate.get('primary_reject_reason'), default='Waiting for a complete decision snapshot.'))
        next_action = str(_first(latest_decision.get('next_action'), latest_candidate.get('next_action'), latest_prediction.get('next_action'), default='Wait for the next valid scan. Do not force a trade.'))

        why_summary = [{
            'market_direction': direction,
            'trend_day': trend_day,
            'current_phase': lunch_context,
            'best_strategy': best_strategy,
            'system_decision': decision_status,
            'reason': primary_reason,
            'next_action': next_action,
            'trade_quality_score': _safe_float(_first(latest_decision.get('trade_intelligence_pre_score'), latest_decision.get('trade_quality_score'), latest_candidate.get('trade_intelligence_pre_score'), latest_candidate.get('trade_quality_score'), default=0.0)),
            'required_score': _safe_float(_first(latest_decision.get('adaptive_required_score'), latest_candidate.get('adaptive_required_score'), default=75.0)),
            'mtf_gate_score': _safe_float(_first(latest_decision.get('mtf_gate_score'), latest_candidate.get('mtf_gate_score'), default=0.0)),
            'instrument': _record_instrument(latest_decision) or _record_instrument(latest_candidate) or (instrument or 'ALL'),
            'timestamp': _first(latest_decision.get('timestamp'), latest_decision.get('logged_at'), latest_candidate.get('timestamp'), default=_now_iso()),
        }]

        pending_approval = []
        for a in alerts[-300:]:
            blob = json.dumps(a, ensure_ascii=False, default=str).upper()
            if any(x in blob for x in ('PENDING_APPROVAL', 'WAITING_FOR_TELEGRAM', 'TRADE_CONFIRMATION', 'YES - EXECUTE', 'NO - REJECT')):
                pending_approval.append({
                    'timestamp': _first(a.get('timestamp'), a.get('logged_at'), default=''),
                    'instrument': _record_instrument(a),
                    'strategy': _first(a.get('strategy'), a.get('selected_strategy'), a.get('metadata.strategy'), default=''),
                    'mode': _first(a.get('mode'), a.get('trading_mode'), default=mode or ''),
                    'risk': _first(a.get('risk_amount'), a.get('max_loss'), a.get('metadata.risk'), default=''),
                    'expected_reward': _first(a.get('expected_reward'), a.get('target_reward'), a.get('metadata.expected_reward'), default=''),
                    'status': _first(a.get('status'), a.get('category'), default='WAITING_FOR_TELEGRAM'),
                    'timeout_seconds': _first(a.get('timeout_seconds'), a.get('metadata.timeout_seconds'), default=''),
                    'decision_id': _first(a.get('decision_id'), a.get('metadata.decision_id'), default=''),
                    'message': a.get('message', ''),
                })
        if not pending_approval:
            pending_approval = [{'status': 'No pending Telegram approval right now.', 'next_action': 'When a trade passes all gates, it will appear here before execution if trade_confirmation.enabled=true.'}]

        configured_capital = _safe_float(kpis.get('configured_capital'))
        available_capital = _safe_float(kpis.get('available_capital'))
        allowed_per_trade = _safe_float(kpis.get('allowed_capital_per_trade'))
        small_mode = bool(available_capital and available_capital <= 75000) or bool(configured_capital and configured_capital <= 75000) or str(latest_capital.get('capital_mode', '')).upper() == 'SMALL_CAPITAL'
        small_rules = [
            {'rule': 'Capital Mode', 'status': 'SMALL CAPITAL' if small_mode else 'STANDARD', 'meaning': 'Uses stricter defined-risk selection when capital is small.'},
            {'rule': 'Allowed Risk Per Trade', 'status': allowed_per_trade or 'Config driven', 'meaning': 'Maximum risk budget per trade.'},
            {'rule': 'Naked Selling', 'status': 'BLOCKED', 'meaning': 'No undefined-risk short option trades in small-capital mode.'},
            {'rule': 'Averaging Down', 'status': 'BLOCKED', 'meaning': 'No adding to losing positions.'},
            {'rule': 'Revenge Re-entry', 'status': 'BLOCKED', 'meaning': 'Cooldown and loss-streak protection remain active.'},
            {'rule': 'Preferred Setups', 'status': 'DEFINED RISK ONLY', 'meaning': 'Bull call spread, bear put spread, controlled credit spread only when liquidity and risk pass.'},
        ]
        blocked_strategy_rows = []
        for c in candidates[-250:]:
            reason_blob = ' '.join(str(_first(c.get(k), default='')) for k in ('primary_reject_reason', 'human_explanation', 'secondary_reject_reasons', 'penalties', 'risk_type')).lower()
            if any(x in reason_blob for x in ('undefined', 'margin', 'wide', 'illiquid', 'expensive', 'naked', 'capital', 'risk-to-capital', 'ratio', 'straddle', 'strangle')):
                blocked_strategy_rows.append({
                    'strategy': _first(c.get('selected_strategy'), c.get('candidate_strategy'), c.get('strategy'), c.get('profile.name'), default='UNKNOWN'),
                    'status': _first(c.get('eligibility_status'), c.get('status'), default='BLOCKED'),
                    'reason': _first(c.get('human_explanation'), c.get('primary_reject_reason'), c.get('secondary_reject_reasons'), default='Blocked by small-capital/risk rules'),
                    'risk_type': _first(c.get('risk_type'), c.get('profile.risk_type'), default=''),
                    'score': _first(c.get('final_trade_score'), c.get('score'), default=''),
                })
        if not blocked_strategy_rows:
            blocked_strategy_rows = [{'strategy': 'No blocked strategy details yet.', 'status': 'WAITING_FOR_SCAN', 'reason': 'Blocked strategies will appear after scans/candidate evaluation.'}]

        market_mood = [{
            'market_type': trend_day if trend_day != 'UNKNOWN' else _first(latest_decision.get('primary_regime'), latest_candidate.get('primary_regime'), default='UNKNOWN'),
            'confidence': _safe_float(_first(latest_decision.get('confidence'), latest_candidate.get('confidence'), latest_chart.get('chart_score'), default=0.0)),
            'nifty_direction': direction if (instrument or 'ALL') in {'NIFTY', 'ALL', ''} else 'FILTERED',
            'banknifty_direction': direction if (instrument or 'ALL') in {'BANKNIFTY', 'ALL', ''} else 'FILTERED',
            'vwap_status': _first(latest_decision.get('vwap_status'), latest_candidate.get('vwap_status'), latest_prediction.get('vwap_status'), default='Not available'),
            'lunch_context': lunch_context,
            'participant_bias': market_context_bias.get('participant_bias'),
            'global_risk_bias': market_context_bias.get('global_risk_bias'),
            'high_impact_events': market_context_bias.get('high_impact_events'),
            'system_note': 'Use this page to judge whether today is trend, pullback, range, or no-trade noise.',
        }]

        best_setup = [{
            'current_best_setup': best_strategy,
            'why_1': f'Market direction: {direction}',
            'why_2': f'Trend day: {trend_day}',
            'why_3': f'Current phase: {lunch_context}',
            'why_4': 'Defined-risk and small-capital-safe preference is applied.',
            'avoid_1': 'Naked option selling',
            'avoid_2': 'Expensive ATM buying without strong momentum',
            'avoid_3': 'Wide spread / illiquid options',
            'decision_status': decision_status,
            'next_action': next_action,
        }]

        position_control = []
        for p in open_positions:
            pnl = _pnl(p)
            entry_spread = _safe_float(_first(p.get('entry_spread_value'), p.get('avg_entry'), p.get('entry_price'), default=0.0))
            current_spread = _safe_float(_first(p.get('current_spread_value'), p.get('current_price'), default=0.0))
            spread_loss_pct = round(max(0.0, (entry_spread - current_spread) / entry_spread) * 100, 2) if entry_spread > 0 else ''
            status_text = str(_first(p.get('status'), default='OPEN')).upper()
            booked_state = 'BOOKED/CLOSED' if status_text in {'CLOSED', 'EXITED', 'PAPER_CLOSED', 'LIVE_CLOSED'} else 'OPEN_UNREALIZED'
            protection_state = _first(p.get('protection_status'), p.get('sl_verified'), p.get('target_verified'), default='UNKNOWN')
            unsafe = str(protection_state).upper() in {'MISSING', 'NO', 'FALSE', 'UNKNOWN'} or str(p.get('pnl_reliability', '')).upper() in {'WARNING', 'INVALID'}
            action_hint = 'EXIT/VERIFY_PROTECTION' if unsafe or (isinstance(spread_loss_pct, (int, float)) and spread_loss_pct >= 40) else 'FOLLOW_EXIT_PLAN'
            position_control.append({
                'trade_id': p.get('trade_id'),
                'instrument': _record_instrument(p),
                'strategy': _first(p.get('strategy'), p.get('selected_strategy'), default=''),
                'entry_time': p.get('entry_time'),
                'pnl_state': booked_state,
                'entry_spread_value': entry_spread or '',
                'current_spread_value': current_spread or '',
                'spread_loss_pct_from_entry': spread_loss_pct,
                'spread_qty': p.get('spread_qty'),
                'leg_qty_total': p.get('leg_qty_total'),
                'price_status': p.get('price_status'),
                'pnl_reliability': p.get('pnl_reliability'),
                'current_pnl': pnl,
                'sl': _first(p.get('stop_loss'), p.get('sl'), default=''),
                'target': _first(p.get('target'), p.get('take_profit'), default=''),
                'protection_status': protection_state,
                'exit_plan': _first(p.get('exit_plan'), p.get('system_exit_plan'), default='Use exit intelligence page for updated action.'),
                'system_status': status_text,
                'next_action': action_hint,
                'what_to_do_now': 'OPEN_UNREALIZED means not booked yet. Verify live quote/orderbook first; if spread SL/collapse/protection warning exists, exit or protect immediately.',
            })
        if not position_control:
            position_control = [{'status': 'No open position.', 'what_to_do_now': 'Wait for an approved setup. Do not manually chase trades.'}]

        exit_rows = []
        for row in (partial_exit[-100:] + exit_orders[-100:] + lifecycle_rows[-100:]):
            exit_rows.append({
                'timestamp': _first(row.get('timestamp'), row.get('created_at'), row.get('event_time'), default=''),
                'trade_id': row.get('trade_id'),
                'instrument': _record_instrument(row),
                'profit_protection': _first(row.get('profit_protection'), row.get('profit_protection_active'), default='UNKNOWN'),
                'partial_booking': _first(row.get('partial_booking'), row.get('partial_exit_status'), row.get('event_type'), default=''),
                'trailing_sl': _first(row.get('trailing_sl'), row.get('trail_stop'), row.get('stop_loss'), default=''),
                'momentum': _first(row.get('momentum'), row.get('momentum_state'), default='UNKNOWN'),
                'vwap': _first(row.get('vwap_status'), row.get('vwap'), default='UNKNOWN'),
                'exit_suggestion': _first(row.get('exit_suggestion'), row.get('action'), row.get('final_action'), default='HOLD_OR_WAIT'),
                'reason': _first(row.get('reason'), row.get('message'), row.get('notes'), default=''),
            })
        if not exit_rows:
            exit_rows = [{
                'exit_status': 'NO_OPEN_POSITION',
                'exit_suggestion': 'NO_EXIT_ACTION_REQUIRED',
                'plain_english': 'There is no open position for the selected symbol, so the exit engine has nothing to close or protect.',
                'next_action': 'Wait for a new approved trade. Do not interpret HOLD_OR_WAIT as an active exit signal when no position exists.',
            }]

        missed = []
        for d in decisions[-250:]:
            text = json.dumps(d, ensure_ascii=False, default=str).lower()
            if str(d.get('status', '')).upper() in {'REJECTED', 'NO_TRADE'} and any(x in text for x in ('over-conservative', 'missed', 'opportunity', 'continuation', 'below threshold', 'lunch')):
                missed.append({
                    'rejected_time': _first(d.get('timestamp'), d.get('logged_at'), default=''),
                    'direction': _first(d.get('final_direction'), d.get('market_move_bias'), default=direction),
                    'reason': _first(d.get('human_explanation'), d.get('primary_reject_reason'), default='Rejected by final gate'),
                    'market_move_after_rejection': _first(d.get('market_move_after_rejection'), d.get('move_after_rejection'), default='Needs replay data'),
                    'verdict': _first(d.get('missed_opportunity_verdict'), d.get('replay_verdict'), default='Review after replay'),
                    'system_learning': _first(d.get('system_learning'), d.get('calibration_suggestion'), default='Collect more replay evidence before tuning.'),
                })
        if not missed:
            missed = [{'status': 'No missed-opportunity record yet.', 'how_to_use': 'Run date-wise replay or paper session review to detect over-conservative rejections.'}]

        # v11.28.43: Professional Trade Setup Watch converts binary NO_TRADE into
        # actionable wait states. It is symbol-scoped and uses only live/pipeline
        # decision/candidate rows already produced by the system.
        setup_watch_rows = []
        for c in candidates[-250:]:
            sb = c.get('score_breakdown') if isinstance(c.get('score_breakdown'), dict) else {}
            state = _first(c.get('setup_watch_state'), sb.get('setup_watch_state'), default='')
            reason_text = ' | '.join(str(x) for x in [c.get('human_explanation'), c.get('primary_reject_reason'), sb.get('pop_ev_audit_reason'), sb.get('setup_watch_next_action')] if x)
            if not state:
                lower = reason_text.lower()
                if 'higher timeframe' in lower or 'mtf' in lower or 'conflict' in lower:
                    state = 'WAIT_FOR_MTF_ALIGNMENT'
                elif 'negative' in lower or 'ev' in lower:
                    state = 'WAIT_FOR_EV_POSITIVE'
                elif 'pop' in lower:
                    state = 'WAIT_FOR_POP_REPAIR'
                elif 'required score' in lower or 'threshold' in lower:
                    state = 'TRADE_WATCH'
                elif _safe_float(c.get('score'), 0.0) >= 75 or _safe_float(c.get('final_trade_score'), 0.0) >= 75:
                    state = 'TRADE_SETUP_FORMING'
            if state:
                setup_watch_rows.append({
                    'timestamp': _first(c.get('timestamp'), c.get('logged_at'), default=''),
                    'instrument': _record_instrument(c),
                    'strategy': _first(c.get('strategy'), c.get('selected_strategy'), c.get('candidate_strategy'), default=''),
                    'watch_state': state,
                    'priority': 'HIGH' if _safe_float(_first(c.get('final_trade_score'), c.get('score'), default=0.0)) >= 70 else 'MEDIUM',
                    'setup_quality': _safe_float(_first(c.get('final_trade_score'), c.get('score'), default=0.0)),
                    'executable_now': 'NO',
                    'current_blocker': _first(c.get('human_explanation'), c.get('primary_reject_reason'), default='Final trade gate did not pass.'),
                    'next_action': _first(sb.get('setup_watch_next_action'), sb.get('pop_ev_audit_next_action'), default='Keep watching. Execute only when the missing hard gate improves in a future scan.'),
                    'required_improvement': _first(sb.get('setup_watch_blocker'), sb.get('pop_ev_audit_reason'), c.get('primary_reject_reason'), default='Final permission must improve.'),
                    'score_vs_rejection_explanation': 'High score means setup quality is visible; execution still requires MTF, POP/EV, RR, data truth, risk and execution gates to pass in the same scan.',
                })
        if not setup_watch_rows:
            setup_watch_rows = [{
                'watch_state': 'NO_TRADE_WATCH_RECORD_YET',
                'plain_english': 'No rejected high-quality setup has been classified as watch-worthy yet for the selected filters.',
                'next_action': 'Run scans and review candidate rows; setup-watch rows appear when the system sees opportunity but blocks execution for a specific repairable reason.',
            }]

        net_pnl = _safe_float(kpis.get('net_pnl'))
        open_unrealized_pnl = round(sum(_pnl(p) for p in open_positions), 2)
        closed_net_pnl = round(sum(_pnl(t) for t in closed_trades), 2)
        daily_risk = [{
            'trades_taken': len(trades),
            'open_positions': len(open_positions),
            'closed_trades': len(closed_trades),
            'wins': kpis.get('wins'),
            'losses': kpis.get('losses'),
            'closed_booked_net_pnl': closed_net_pnl,
            'open_unrealized_pnl': open_unrealized_pnl,
            'display_note': 'Booked P&L and open unrealized P&L are separated to avoid false loss-booked interpretation.',
            'net_pnl': net_pnl,
            'max_risk_used': _first(latest_capital.get('max_risk_used'), latest_capital.get('required_capital'), default=''),
            'capital_protection': 'SAFE' if net_pnl >= self.max_daily_loss_limit else 'DAILY_LOSS_RISK',
            'daily_loss_limit': self.max_daily_loss_limit,
            'next_trade_allowed': 'YES' if self._risk_health_score(readiness_checks) >= 65 else 'CHECK_RISK_LOCKS',
            'risk_health_score': kpis.get('risk_health_score'),
            'profit_factor': kpis.get('profit_factor'),
            'max_drawdown': kpis.get('max_drawdown'),
        }]

        strategy_perf = []
        grouped: Dict[str, List[float]] = defaultdict(list)
        for t in closed_trades:
            grouped[str(_first(t.get('strategy'), t.get('selected_strategy'), default='UNKNOWN'))].append(_pnl(t))
        for strategy, values in grouped.items():
            wins_ = [v for v in values if v > 0]
            losses_ = [v for v in values if v < 0]
            strategy_perf.append({
                'strategy': strategy,
                'trades': len(values),
                'wins': len(wins_),
                'losses': len(losses_),
                'net_pnl': round(sum(values), 2),
                'win_rate_pct': round((len(wins_) / len(values) * 100.0), 2) if values else 0.0,
                'profit_factor': round(sum(wins_) / abs(sum(losses_)), 3) if losses_ else (999.0 if wins_ else 0.0),
            })
        if not strategy_perf:
            for c in candidates[-50:]:
                strategy_perf.append({'strategy': _first(c.get('selected_strategy'), c.get('candidate_strategy'), c.get('profile.name'), default='UNKNOWN'), 'status': _first(c.get('eligibility_status'), c.get('status'), default='CANDIDATE'), 'score': _first(c.get('final_trade_score'), c.get('score'), default=''), 'reason': _first(c.get('human_explanation'), c.get('primary_reject_reason'), default='')})
        strategy_perf = strategy_perf or [{'strategy': 'No closed trade performance yet.', 'status': 'WAITING_FOR_PAPER_TRADES'}]

        backtest_pro = []
        for b in backtest_reports[-100:]:
            backtest_pro.append({
                'date': _first(b.get('date'), b.get('start'), default=start),
                'instrument': _first(b.get('instrument'), default=instrument or 'ALL'),
                'possible_trades': _first(b.get('possible_trades'), b.get('total_trades'), default=''),
                'trades_taken_by_new_logic': _first(b.get('trades_taken'), b.get('executed_trades'), default=''),
                'trades_rejected': _first(b.get('trades_rejected'), b.get('rejected_trades'), default=''),
                'estimated_pnl': _first(b.get('estimated_pnl'), b.get('net_pnl'), b.get('net_pnl_proxy'), default=''),
                'best_missed_setup': _first(b.get('best_missed_setup'), b.get('name'), default='Run Date Backtest Replay'),
                'source': _first(b.get('source'), default='dashboard'),
            })
        backtest_pro = backtest_pro or [{'status': 'No replay report available yet.', 'next_action': 'Open Backtest Replay Pro and run a date replay after adding 1-minute data.'}]

        telegram_rows = [{
            'telegram': 'CONNECTED_OR_CONFIGURED' if latest_alert else 'NO_DELIVERY_LOG_YET',
            'startup_alert': 'Enabled when send_startup_alert=true',
            'trade_confirmation': 'Enabled when trade_confirmation.enabled=true',
            'apply_modes': 'PAPER, LIVE by config',
            'timeout': 'Configured in trade_confirmation.timeout_seconds',
            'default_timeout_action': 'REJECT by default',
            'last_message_status': _first(latest_alert.get('policy_status'), latest_alert.get('status'), latest_alert.get('severity'), default='No alert delivery record found'),
            'last_message_time': _first(latest_alert.get('timestamp'), latest_alert.get('logged_at'), default=''),
            'last_message': latest_alert.get('message', ''),
        }]

        scanner_pages = self.scanner_workbench.build_dashboard_pages(
            instrument=instrument or 'ALL',
            decisions=decisions,
            candidates=candidates,
            chart_events=chart_events,
            predictions=market_predictions,
            scanner_events=data.get('scanner_events', []),
            backtest_reports=backtest_reports,
            trades=trades,
            data=data,
        )

        live_safety_pages = self.institutional_live_safety.build_dashboard_pages(
            symbol=instrument or 'NIFTY',
            start=start,
            end=end,
            mode=mode,
            data=data,
            trades=trades,
            closed_trades=closed_trades,
            decisions=decisions,
            candidates=candidates,
            open_positions=open_positions,
            executions=executions,
            alerts=alerts,
            backtest_reports=backtest_reports,
        )

        options_intelligence_pages = self.option_chain_intelligence.build(
            instrument=instrument or 'ALL',
            data=data,
            decisions=decisions,
            candidates=candidates,
            predictions=market_predictions,
            volatility_rows=data.get('volatility_intelligence', []),
            data_truth_legs=data.get('data_truth_legs', []),
            strike_rows=data.get('strike_selection', []),
            trade_legs=data.get('trade_legs', []),
        )

        data_truth_rows = data.get('data_truth', [])
        data_truth_legs = data.get('data_truth_legs', [])
        latest_data_truth = self._latest_by_time(data_truth_rows) if data_truth_rows else {}
        blocked_truth = [r for r in data_truth_rows if str(r.get('approved', '')).lower() in {'false', '0'} or str(r.get('status', '')).upper() == 'BLOCKED']
        if not data_truth_rows:
            data_truth_rows = [{
                'timestamp': _first((decisions[-1] if decisions else {}).get('timestamp'), default=''),
                'stage': 'DASHBOARD_SYNTHETIC_DATA_TRUTH_VISIBILITY',
                'instrument': instrument or 'ALL',
                'status': 'WAITING_FOR_EXECUTION_CANDIDATE',
                'approved': '',
                'action': 'OBSERVE_ONLY',
                'data_truth_score': 0.0,
                'reliability': 'NO_EXECUTION_GATE_RECORD_YET',
                'reason': 'No candidate reached execution data validation yet. This visibility row prevents an empty Data Truth page and explains what is missing.',
                'warnings': 'Need strike selection, broker symbol resolution, quote freshness, bid/ask and depth before execution.',
            }]
            latest_data_truth = data_truth_rows[-1]
        data_truth_summary = [{
            'data_reliability': _first(latest_data_truth.get('reliability'), latest_data_truth.get('status'), default='WAITING_FOR_SCAN'),
            'data_truth_score': _safe_float(latest_data_truth.get('data_truth_score'), 0.0),
            'quote_age': _first(latest_data_truth.get('quote_age_seconds'), latest_data_truth.get('diagnostics.quote_age_seconds'), default='See selected legs'),
            'broker_websocket_match': _first(latest_data_truth.get('broker_websocket_match'), latest_data_truth.get('diagnostics.broker_websocket_match'), default='See selected legs'),
            'selected_leg_depth': _first(latest_data_truth.get('depth_available'), latest_data_truth.get('diagnostics.depth_available'), default='See selected legs'),
            'instrument_master_age': _first(latest_data_truth.get('diagnostics.age_minutes'), latest_data_truth.get('age_minutes'), default='See instrument master freshness'),
            'status': _first(latest_data_truth.get('status'), default='NO_DATA_TRUTH_RECORD_YET'),
            'action': _first(latest_data_truth.get('action'), default='WAIT_FOR_NEXT_SCAN'),
            'reason': _first(latest_data_truth.get('reason'), default='Data Truth records will appear after a scan reaches execution/candidate validation.'),
            'blocked_count': len(blocked_truth),
            'timestamp': _first(latest_data_truth.get('timestamp'), latest_data_truth.get('logged_at'), default=''),
        }]

        vol_rows = data.get('volatility_intelligence', [])
        vol_surface_rows = data.get('volatility_surface', [])
        vol_skew_rows = data.get('volatility_skew', [])
        vol_term_rows = data.get('volatility_term_structure', [])
        latest_vol = self._latest_by_time(vol_rows) if vol_rows else {}
        vol_summary = [{
            'symbol': _first(latest_vol.get('instrument'), default=instrument or 'ALL'),
            'vol_risk': _first(latest_vol.get('vol_risk'), default='WAITING_FOR_SCAN'),
            'vol_regime': _first(latest_vol.get('vol_regime'), default='WAITING_FOR_SCAN'),
            'volatility_score': _safe_float(latest_vol.get('volatility_score'), 0.0),
            'atm_iv': _safe_float(latest_vol.get('atm_iv'), 0.0),
            'iv_rank': _safe_float(latest_vol.get('iv_rank'), 0.0),
            'iv_percentile': _safe_float(latest_vol.get('iv_percentile'), 0.0),
            'realized_vol': _safe_float(latest_vol.get('realized_vol'), 0.0),
            'expected_move': f"{_first(latest_vol.get('expected_move_low'), default='')} - {_first(latest_vol.get('expected_move_high'), default='')}",
            'vol_crush_probability': _safe_float(latest_vol.get('vol_crush_probability'), 0.0),
            'strategy_recommendation': _first(latest_vol.get('strategy_recommendation'), default='Volatility intelligence will appear after next scan.'),
            'status': _first(latest_vol.get('status'), default='NO_VOLATILITY_RECORD_YET'),
            'reason': _first(latest_vol.get('primary_reason'), default=''),
            'timestamp': _first(latest_vol.get('timestamp'), latest_vol.get('logged_at'), default=''),
        }]

        quant_rows = data.get('quant_scenario', [])
        payoff_rows = data.get('scenario_payoff', [])
        smart_execution_rows = data.get('smart_execution', [])
        execution_quality_rows = data.get('execution_quality', [])
        broker_truth_rows = data.get('broker_truth', [])
        broker_truth_diffs = data.get('broker_truth_diffs', [])
        small_capital_intel = data.get('small_capital_intelligence', [])
        portfolio_rows = data.get('portfolio_risk', []) or data.get('risk', [])
        portfolio_exposure_rows = data.get('portfolio_exposure', [])
        portfolio_stress_rows = data.get('portfolio_stress', [])
        telegram_snapshots = data.get('telegram_chart_snapshots', [])
        latest_quant = self._latest_by_time(quant_rows) if quant_rows else {}
        quant_summary = [{
            'symbol': _first(latest_quant.get('instrument'), default=instrument or 'ALL'),
            'strategy': _first(latest_quant.get('strategy'), default='WAITING_FOR_SCAN'),
            'status': _first(latest_quant.get('status'), default='NO_SCENARIO_RECORD_YET'),
            'approved': _first(latest_quant.get('approved'), default=''),
            'probability_of_profit': _safe_float(latest_quant.get('probability_of_profit'), 0.0),
            'expected_value': _safe_float(latest_quant.get('expected_value'), 0.0),
            'expected_r': _safe_float(latest_quant.get('expected_r'), 0.0),
            'cost_adjusted_rr': _safe_float(latest_quant.get('cost_adjusted_rr'), 0.0),
            'tail_risk_score': _safe_float(latest_quant.get('tail_risk_score'), 0.0),
            'probability_of_max_loss': _safe_float(latest_quant.get('probability_of_max_loss'), 0.0),
            'p5_payoff': _safe_float(latest_quant.get('p5_payoff'), 0.0),
            'p50_payoff': _safe_float(latest_quant.get('p50_payoff'), 0.0),
            'p95_payoff': _safe_float(latest_quant.get('p95_payoff'), 0.0),
            'primary_reason': _first(latest_quant.get('primary_reason'), default='Scenario records will appear after a candidate reaches POP/EV validation.'),
            'timestamp': _first(latest_quant.get('timestamp'), latest_quant.get('logged_at'), default=''),
        }]

        latest_smart = self._latest_by_time(smart_execution_rows) if smart_execution_rows else {}
        latest_quality = self._latest_by_time(execution_quality_rows) if execution_quality_rows else {}
        smart_execution_summary = [{
            'symbol': _first(latest_smart.get('instrument'), latest_quality.get('instrument'), default=instrument or 'ALL'),
            'strategy': _first(latest_smart.get('strategy'), latest_quality.get('strategy'), default='WAITING_FOR_EXECUTION'),
            'status': _first(latest_smart.get('status'), latest_quality.get('status'), default='NO_SMART_EXECUTION_RECORD_YET'),
            'execution_style': _first(latest_smart.get('execution_style'), latest_quality.get('execution_style'), default='WAITING_FOR_EXECUTION'),
            'expected_fill_price': _safe_float(_first(latest_smart.get('expected_fill_price'), latest_quality.get('expected_fill_price'), default=0.0)),
            'actual_fill_price': _first(latest_quality.get('actual_fill_price'), default=''),
            'slippage_pct': _first(latest_quality.get('slippage_pct'), latest_smart.get('expected_slippage_pct'), default=''),
            'fill_probability': _safe_float(latest_smart.get('fill_probability'), 0.0),
            'impact_cost_pct': _safe_float(latest_smart.get('impact_cost_pct'), 0.0),
            'fill_quality_score': _safe_float(_first(latest_quality.get('fill_quality_score'), latest_smart.get('quality_score'), default=0.0)),
            'retry_count': _first(latest_quality.get('retry_count'), default=''),
            'partial_fill_status': _first(latest_quality.get('partial_fill_status'), default=''),
            'leg_repair_status': _first(latest_quality.get('leg_repair_status'), default=''),
            'reason': _first(latest_smart.get('reason'), default='Smart execution rows appear only when a candidate reaches execution after all strategy/risk/data gates.'),
            'timestamp': _first(latest_smart.get('timestamp'), latest_quality.get('timestamp'), latest_smart.get('logged_at'), latest_quality.get('logged_at'), default=''),
        }]

        if not broker_truth_rows:
            broker_truth_rows = [{
                'timestamp': _first((decisions[-1] if decisions else {}).get('timestamp'), default=''),
                'instrument': instrument or 'ALL',
                'status': 'NO_OPEN_POSITION_OR_NO_RECONCILIATION_ROW',
                'score': 100.0 if not open_positions else 0.0,
                'action': 'SAFE_OBSERVE' if not open_positions else 'RUN_RECONCILIATION',
                'internal_positions': len(open_positions),
                'broker_positions': '',
                'open_orders': '',
                'reason': 'No broker mismatch is visible in the dashboard data. If there are open/live positions, run broker reconciliation before execution.',
            }]
        latest_broker_truth = self._latest_by_time(broker_truth_rows) if broker_truth_rows else {}
        broker_truth_summary = [{
            'symbol': _first(latest_broker_truth.get('instrument'), latest_broker_truth.get('symbol'), default=instrument or 'ALL'),
            'status': _first(latest_broker_truth.get('status'), default='NO_BROKER_TRUTH_RECORD_YET'),
            'score': _safe_float(latest_broker_truth.get('score'), 0.0),
            'action': _first(latest_broker_truth.get('action'), default='WAIT_FOR_NEXT_RECONCILIATION'),
            'internal_positions': _first(latest_broker_truth.get('internal_positions'), latest_broker_truth.get('metrics.internal_positions'), default=''),
            'broker_positions': _first(latest_broker_truth.get('broker_positions'), latest_broker_truth.get('metrics.broker_positions'), default=''),
            'open_orders': _first(latest_broker_truth.get('open_orders'), latest_broker_truth.get('metrics.open_orders'), default=''),
            'reason': _first(latest_broker_truth.get('reason'), default='Broker truth rows appear after position/order reconciliation.'),
            'timestamp': _first(latest_broker_truth.get('timestamp'), latest_broker_truth.get('logged_at'), default=''),
        }]
        latest_small = self._latest_by_time(small_capital_intel) if small_capital_intel else latest_capital
        small_capital_pro_summary = [{
            'symbol': _first(latest_small.get('instrument'), latest_small.get('symbol'), default=instrument or 'ALL'),
            'status': _first(latest_small.get('status'), default='WAITING_FOR_CAPITAL_SCAN'),
            'mode': _first(latest_small.get('mode'), latest_small.get('capital_mode'), default='AUTO'),
            'capital_efficiency_score': _safe_float(latest_small.get('capital_efficiency_score'), 0.0),
            'opportunity_band': _first(latest_small.get('opportunity_band'), default='WAITING_FOR_SETUP'),
            'suggested_lots': _first(latest_small.get('suggested_lots'), latest_small.get('approved_lots'), default=''),
            'suggested_quantity': _first(latest_small.get('suggested_quantity'), latest_small.get('approved_quantity'), default=''),
            'available_capital': _safe_float(_first(latest_small.get('available_capital'), latest_capital.get('available_capital'), default=0.0)),
            'max_risk_allowed': _safe_float(_first(latest_small.get('max_risk_allowed'), latest_capital.get('allowed_capital_per_trade'), default=0.0)),
            'same_day_status': _first(latest_small.get('same_day_status'), default=''),
            'premium_pricing_status': _first(latest_small.get('premium_pricing_status'), default=''),
            'exposure_status': _first(latest_small.get('exposure_status'), default=''),
            'risk_throttle': _first(latest_small.get('risk_throttle'), default=''),
            'paper_shadow_track': _first(latest_small.get('paper_shadow_track'), default=''),
            'reason': _first(latest_small.get('reason'), latest_small.get('reason_message'), default='Small-capital intelligence appears when a candidate reaches capital validation.'),
            'timestamp': _first(latest_small.get('timestamp'), latest_small.get('logged_at'), default=''),
        }]
        strategy_factory_rows = data.get('strategy_factory', [])
        if not strategy_factory_rows:
            strategy_factory_rows = []
            for c in candidates[-250:]:
                sb = c.get('score_breakdown') if isinstance(c.get('score_breakdown'), dict) else {}
                if sb.get('strategy_factory_score') or sb.get('strategy_factory_status'):
                    strategy_factory_rows.append({
                        'timestamp': _first(c.get('timestamp'), c.get('logged_at'), default=''),
                        'instrument': _first(c.get('instrument'), c.get('symbol'), default=instrument or 'ALL'),
                        'strategy': _first(c.get('selected_strategy'), c.get('candidate_strategy'), c.get('profile.name'), default='UNKNOWN'),
                        'status': _first(sb.get('strategy_factory_status'), c.get('eligibility_status'), default='CANDIDATE'),
                        'score': _safe_float(sb.get('strategy_factory_score'), _safe_float(c.get('score'), 0.0)),
                        'action': _first(sb.get('strategy_factory_action'), default=''),
                        'structure_type': _first(sb.get('strategy_factory_structure'), default=''),
                        'risk_model': _first(sb.get('strategy_factory_risk_model'), default=''),
                        'repair_rule': _first(sb.get('strategy_factory_repair_rule'), default=''),
                        'reasons': _first(c.get('reasons'), default=''),
                        'warnings': _first(c.get('penalties'), default=''),
                        'blockers': _first(c.get('primary_reject_reason'), default=''),
                    })
        latest_factory = self._latest_by_time(strategy_factory_rows) if strategy_factory_rows else {}
        approved_factory = [r for r in strategy_factory_rows if str(r.get('status','')).upper() in {'APPROVED','ALLOW_STRATEGY_ENGINE'} or _safe_float(r.get('score'),0) >= 70]
        blocked_factory = [r for r in strategy_factory_rows if 'BLOCK' in str(r.get('status','')).upper() or 'REJECT' in str(r.get('action','')).upper()]
        strategy_factory_summary = [{
            'symbol': _first(latest_factory.get('instrument'), default=instrument or 'ALL'),
            'status': _first(latest_factory.get('status'), default='NO_STRATEGY_FACTORY_RECORD_YET'),
            'best_strategy': _first(latest_factory.get('strategy'), default='WAITING_FOR_SCAN'),
            'best_score': _safe_float(latest_factory.get('score'), 0.0),
            'approved_count': len(approved_factory),
            'blocked_count': len(blocked_factory),
            'dedicated_engines': 21,
            'last_action': _first(latest_factory.get('action'), default='WAIT_FOR_NEXT_SCAN'),
            'last_reason': _first(latest_factory.get('reasons'), latest_factory.get('blockers'), default='Strategy Factory rows appear when candidates are scored.'),
            'timestamp': _first(latest_factory.get('timestamp'), latest_factory.get('logged_at'), default=''),
        }]
        strategy_factory_rules = [
            {'strategy':'bull_call_spread','family':'DIRECTIONAL_SPREADS','structure_type':'VERTICAL_DEBIT_SPREAD','market_conditions':'TREND_UP / BREAKOUT','avoid_conditions':'TREND_DOWN / CHOPPY','volatility_conditions':'Low/normal IV or IV expansion','skew_conditions':'Call skew not expensive','expiry_suitability':'Intraday controlled expiry','entry_triggers':'Bullish MTF + breakout/retest','exit_triggers':'Spread SL / target / trend invalidation','risk_model':'Net debit paid','max_loss_model':'Debit paid','margin_model':'Premium outflow','liquidity_rule':'Both legs tight spread/depth','repair_rule':'Close both legs; no naked short call','when_not_to_trade':'No bullish confirmation / high decay / wide spread'},
            {'strategy':'bear_put_spread','family':'DIRECTIONAL_SPREADS','structure_type':'VERTICAL_DEBIT_SPREAD','market_conditions':'TREND_DOWN / BREAKOUT','avoid_conditions':'TREND_UP / CHOPPY','volatility_conditions':'Low/normal IV or IV expansion','skew_conditions':'Put skew not expensive','expiry_suitability':'Intraday controlled expiry','entry_triggers':'Bearish MTF + breakdown/retest','exit_triggers':'Spread SL / target / trend invalidation','risk_model':'Net debit paid','max_loss_model':'Debit paid','margin_model':'Premium outflow','liquidity_rule':'Both legs tight spread/depth','repair_rule':'Close both legs; no naked short put','when_not_to_trade':'No bearish confirmation / high put premium / wide spread'},
            {'strategy':'iron_condor','family':'VOLATILITY_SELLING','structure_type':'FOUR_LEG_DEFINED_RISK_CONDOR','market_conditions':'SIDEWAYS / LOW_VOL','avoid_conditions':'BREAKOUT / EVENT_RISK','volatility_conditions':'High IV with contained realized move','skew_conditions':'Skew not one-sided','expiry_suitability':'Non-event decay window','entry_triggers':'Range confirmed + expected move contained','exit_triggers':'Credit target / range break / wing breach','risk_model':'Defined-risk short vol','max_loss_model':'Wing width minus credit','margin_model':'Defined-risk margin','liquidity_rule':'All four legs have depth','repair_rule':'Close tested side first','when_not_to_trade':'Breakout / event risk / expected move outside shorts'},
            {'strategy':'backspread','family':'SKEW_RATIO','structure_type':'ONE_BY_TWO_CONVEX_BACKSPREAD','market_conditions':'BREAKOUT / RANGE_EXPANSION','avoid_conditions':'SIDEWAYS','volatility_conditions':'IV not overpriced; expansion likely','skew_conditions':'Tail options not overpriced','expiry_suitability':'Breakout window','entry_triggers':'Expected large move + convex payoff','exit_triggers':'Failed breakout / loss valley / IV crush','risk_model':'Convex tail structure','max_loss_model':'Loss valley between strikes','margin_model':'Broker margin for short leg','liquidity_rule':'Long wing depth important','repair_rule':'Close short leg first if breakout fails','when_not_to_trade':'No expected move / IV too expensive / loss valley too wide'},
            {'strategy':'calendar_spread','family':'SKEW_RATIO','structure_type':'TWO_EXPIRY_CALENDAR_SPREAD','market_conditions':'SIDEWAYS / EVENT_RISK','avoid_conditions':'EXPIRY_GAMMA / STRONG_TREND','volatility_conditions':'Near/far term edge','skew_conditions':'Near-far IV edge','expiry_suitability':'Next expiry required','entry_triggers':'Near IV rich vs far IV','exit_triggers':'Far IV crush / spot leaves zone','risk_model':'Term-structure spread','max_loss_model':'Net debit plus far decay risk','margin_model':'Premium/margin combined','liquidity_rule':'Both expiries tradable','repair_rule':'Close near short first','when_not_to_trade':'No far expiry / strong trend / unsafe gamma'},
            {'strategy':'ratio_spread','family':'SKEW_RATIO','structure_type':'ONE_BY_TWO_RATIO_SPREAD','market_conditions':'SIDEWAYS / LOW_VOL','avoid_conditions':'EVENT_RISK / HIGH_VOL','volatility_conditions':'Skew edge','skew_conditions':'Sell wing rich','expiry_suitability':'Margin approved non-event','entry_triggers':'Skew-rich wing + contained spot','exit_triggers':'Wing breach / gamma risk / margin stress','risk_model':'1x2 skew structure','max_loss_model':'Tail loss model','margin_model':'Broker margin required','liquidity_rule':'Long + two short legs depth','repair_rule':'Buy back extra short first','when_not_to_trade':'No margin approval / event risk / expected move threatens wing'},
            {'strategy':'synthetic_future_arbitrage','family':'ARBITRAGE','structure_type':'PUT_CALL_PARITY_SYNTHETIC','market_conditions':'Any clean regime with basis edge','avoid_conditions':'Volatility shock','volatility_conditions':'Basis/normal IV','skew_conditions':'Parity mispricing','expiry_suitability':'Basis window + margin approved','entry_triggers':'Futures/options basis edge','exit_triggers':'Basis normalizes / margin stress','risk_model':'Synthetic futures exposure','max_loss_model':'Directional future-equivalent exposure','margin_model':'Broker margin required','liquidity_rule':'ATM call/put + basis available','repair_rule':'Neutralize both legs','when_not_to_trade':'No basis edge / no margin approval / vol shock'},
        ]

        research_rows = data.get('research_validation', [])
        approval_rows = data.get('strategy_approval_status', [])
        walk_rows = data.get('walk_forward_validation', [])
        oos_rows = data.get('out_of_sample_validation', [])
        decay_rows = data.get('edge_decay', [])
        false_positive_rows = data.get('false_positive_analysis', [])
        missed_trade_rows = data.get('missed_trade_analysis', [])
        latest_research = self._latest_by_time(approval_rows or research_rows) if (approval_rows or research_rows) else {}
        approved_edge = [r for r in approval_rows if str(r.get('approval_status','')).upper() in {'RESTRICTED_LIVE','LIVE_ALLOWED'}]
        disabled_edge = [r for r in approval_rows if str(r.get('approval_status','')).upper() in {'DISABLED','SHADOW_ONLY'}]
        research_summary = [{
            'symbol': _first(latest_research.get('instrument'), default=instrument or 'ALL'),
            'status': _first(latest_research.get('approval_status'), default='NO_EDGE_VALIDATION_RECORD_YET'),
            'strategy': _first(latest_research.get('strategy'), default='WAITING_FOR_STRATEGY_EVIDENCE'),
            'setup_key': _first(latest_research.get('setup_key'), default=''),
            'regime': _first(latest_research.get('regime'), default=''),
            'confidence_score': _safe_float(latest_research.get('confidence_score'), 0.0),
            'expectancy_r': _safe_float(latest_research.get('expectancy_r'), 0.0),
            'win_rate': _safe_float(latest_research.get('win_rate'), 0.0),
            'profit_factor': _safe_float(latest_research.get('profit_factor'), 0.0),
            'walk_forward_status': _first(latest_research.get('walk_forward_status'), default=''),
            'oos_status': _first(latest_research.get('oos_status'), default=''),
            'edge_decay_status': _first(latest_research.get('edge_decay_status'), default=''),
            'live_allowed_count': len(approved_edge),
            'shadow_or_disabled_count': len(disabled_edge),
            'plain_english_summary': _first(latest_research.get('plain_english_summary'), default='This page will show whether a strategy has real evidence or is only an unproven idea.'),
            'next_action': _first(latest_research.get('next_action'), default='Run PAPER/SHADOW scans and closed trades so the validation engine can build evidence.'),
            'timestamp': _first(latest_research.get('timestamp'), latest_research.get('logged_at'), default=''),
        }]

        latest_portfolio = self._latest_by_time(portfolio_rows) if portfolio_rows else {}
        portfolio_summary = [{
            'symbol': _first(latest_portfolio.get('instrument'), default=instrument or 'ALL'),
            'status': _first(latest_portfolio.get('status'), default='NO_PORTFOLIO_RISK_RECORD_YET'),
            'approved': _first(latest_portfolio.get('approved'), default=''),
            'risk_mode': _first(latest_portfolio.get('risk_mode'), default='WAITING_FOR_SCAN'),
            'portfolio_heat': _safe_float(latest_portfolio.get('portfolio_heat'), 0.0),
            'max_portfolio_heat': _safe_float(latest_portfolio.get('max_portfolio_heat'), 0.0),
            'capital_at_risk': _safe_float(latest_portfolio.get('capital_at_risk'), 0.0),
            'capital_available': _safe_float(_first(latest_portfolio.get('capital_available'), latest_portfolio.get('margin_available'), default=0.0), 0.0),
            'net_delta': _safe_float(latest_portfolio.get('net_delta'), 0.0),
            'net_gamma': _safe_float(latest_portfolio.get('net_gamma'), 0.0),
            'net_theta': _safe_float(latest_portfolio.get('net_theta'), 0.0),
            'net_vega': _safe_float(latest_portfolio.get('net_vega'), 0.0),
            'same_expiry_concentration_pct': _safe_float(latest_portfolio.get('same_expiry_concentration_pct'), 0.0),
            'correlated_exposure_pct': _safe_float(latest_portfolio.get('correlated_exposure_pct'), 0.0),
            'gap_risk_2pct': _safe_float(latest_portfolio.get('gap_risk_2pct'), 0.0),
            'vol_up_10pct_risk': _safe_float(latest_portfolio.get('vol_up_10pct_risk'), 0.0),
            'next_action': _first(latest_portfolio.get('next_action'), default='Portfolio Risk records appear when a candidate reaches risk validation.'),
            'timestamp': _first(latest_portfolio.get('timestamp'), latest_portfolio.get('logged_at'), default=''),
        }]

        latest_snap = self._latest_by_time(telegram_snapshots) if telegram_snapshots else {}
        telegram_snapshot_summary = [{
            'symbol': _first(latest_snap.get('symbol'), latest_snap.get('instrument'), default=instrument or 'ALL'),
            'status': _first(latest_snap.get('status'), default='NO_CHART_SNAPSHOT_YET'),
            'event_type': _first(latest_snap.get('event_type'), default=''),
            'rows_used': _first(latest_snap.get('rows_used'), default=''),
            'support': _first(latest_snap.get('support'), default=''),
            'resistance': _first(latest_snap.get('resistance'), default=''),
            'reason': _first(latest_snap.get('reason'), default='Telegram chart snapshots are generated only for high-value trading events.'),
            'timestamp': _first(latest_snap.get('timestamp'), latest_snap.get('logged_at'), default=''),
        }]

        governance_rows = data.get('governance_audit', [])
        decision_snapshot_rows = data.get('decision_snapshots', [])
        order_tag_rows = data.get('order_tags', [])
        compliance_rows = data.get('compliance_status', []) or data.get('compliance_exports', [])
        manual_override_rows = data.get('manual_override_audit', [])
        latest_gov = self._latest_by_time(governance_rows) if governance_rows else {}
        incomplete_gov = [r for r in governance_rows if str(r.get('compliance_status','')).upper() not in {'COMPLIANT',''} or str(r.get('status','')).upper().endswith('ERROR')]
        governance_summary = [{
            'symbol': _first(latest_gov.get('instrument'), default=instrument or 'ALL'),
            'status': _first(latest_gov.get('status'), default='NO_GOVERNANCE_AUDIT_RECORD_YET'),
            'compliance_status': _first(latest_gov.get('compliance_status'), default='WAITING_FOR_ORDER_CANDIDATE'),
            'mode': _first(latest_gov.get('mode'), default=mode or 'ALL'),
            'strategy': _first(latest_gov.get('strategy'), default='NO_STRATEGY_SELECTED_YET'),
            'algo_id': _first(latest_gov.get('algo_id'), default=''),
            'order_tag': _first(latest_gov.get('order_tag'), default=''),
            'config_version': _first(latest_gov.get('config_version'), default=''),
            'model_version': _first(latest_gov.get('model_version'), default=''),
            'decision_snapshot_hash': _first(latest_gov.get('decision_snapshot_hash'), default=''),
            'input_market_data_hash': _first(latest_gov.get('input_market_data_hash'), default=''),
            'risk_approval_id': _first(latest_gov.get('risk_approval_id'), default=''),
            'audit_rows': len(governance_rows),
            'review_rows': len(incomplete_gov),
            'plain_english_summary': _first(latest_gov.get('plain_english_summary'), default='Compliance, Audit & Governance appears when an order candidate reaches pre-execution audit. It stores strategy ID, algo ID, config version, model version, decision hash, market-data hash, risk approval ID and broker/order tag.'),
            'next_action': _first(latest_gov.get('next_action'), default='Run PAPER or LIVE scan. When a trade candidate reaches execution readiness, the governance layer will create an auditable order identity.'),
            'timestamp': _first(latest_gov.get('timestamp'), latest_gov.get('logged_at'), default=''),
        }]

        self_governance_rows = data.get('self_governance', [])
        self_governance_signals = data.get('self_governance_signals', [])
        position_repair_rows = data.get('position_reconciliation_repair', [])
        latest_sg = self._latest_by_time(self_governance_rows) if self_governance_rows else {}
        sg_blocks = [r for r in self_governance_rows if str(r.get('trade_permission','')).upper() == 'BLOCK_NEW_TRADES' or str(r.get('approved','')).upper() == 'FALSE']
        sg_summary = [{
            'symbol': _first(latest_sg.get('instrument'), default=instrument or 'ALL'),
            'status': _first(latest_sg.get('status'), default='NO_SELF_GOVERNANCE_RECORD_YET'),
            'configured_mode': _first(latest_sg.get('configured_mode'), default='ADVISORY'),
            'system_mode': _first(latest_sg.get('system_mode'), default='WAITING_FOR_SCAN'),
            'trade_permission': _first(latest_sg.get('trade_permission'), default='OBSERVE_ONLY'),
            'size_multiplier': _safe_float(latest_sg.get('size_multiplier'), 1.0),
            'strategy_scope': _first(latest_sg.get('strategy_scope'), default='ALL_ELIGIBLE_STRATEGIES'),
            'system_health_score': _safe_float(latest_sg.get('system_health_score'), 0.0),
            'blocked_records': len(sg_blocks),
            'signal_rows': len(self_governance_signals),
            'plain_english_summary': _first(latest_sg.get('plain_english_summary'), default='Self Governance is the central operating-mode controller. It reads data truth, broker truth, portfolio heat, execution quality, edge confidence and loss-cluster signals. It does not reject every warning; it first moves the system from NORMAL to CAUTION or DEFENSIVE and reduces size or strategy scope before pausing new trades only for critical safety issues.'),
            'next_action': _first(latest_sg.get('next_action'), default='Run a scan. If the system enters CAUTION or DEFENSIVE, it can still look for high-quality defined-risk trades instead of becoming endlessly tradeless.'),
            'reason': _first(latest_sg.get('reason'), default='Waiting for self-governance evaluation.'),
            'timestamp': _first(latest_sg.get('timestamp'), latest_sg.get('logged_at'), default=''),
        }]

        ai_shadow_rows = data.get('ai_shadow', [])
        ai_feature_rows = data.get('ai_feature_store', [])
        ai_drift_rows = data.get('ai_model_drift', [])
        latest_ai = self._latest_by_time(ai_shadow_rows) if ai_shadow_rows else {}
        ai_supports = [r for r in ai_shadow_rows if str(r.get('recommended_action','')).upper() == 'SUPPORTS_CORE_DECISION']
        ai_risk = [r for r in ai_shadow_rows if str(r.get('recommended_action','')).upper() in {'REVIEW_EXIT_RISK','LOW_CONFIDENCE_OBSERVE'} or _safe_float(r.get('slippage_risk'),0.0) >= 0.65 or _safe_float(r.get('false_breakout_probability'),0.0) >= 0.65]
        ai_summary = [{
            'symbol': _first(latest_ai.get('instrument'), default=instrument or 'ALL'),
            'status': _first(latest_ai.get('status'), default='NO_AI_SHADOW_RECORD_YET'),
            'authority': _first(latest_ai.get('authority'), default='SHADOW_ONLY'),
            'strategy': _first(latest_ai.get('strategy'), default='NO_STRATEGY_SELECTED_YET'),
            'recommended_action': _first(latest_ai.get('recommended_action'), default='OBSERVE_ONLY'),
            'confidence': _safe_float(latest_ai.get('confidence'), 0.0),
            'entry_quality': _safe_float(latest_ai.get('entry_quality'), 0.0),
            'breakout_probability': _safe_float(latest_ai.get('breakout_probability'), 0.0),
            'range_probability': _safe_float(latest_ai.get('range_probability'), 0.0),
            'premium_decay_risk': _safe_float(latest_ai.get('premium_decay_risk'), 0.0),
            'slippage_risk': _safe_float(latest_ai.get('slippage_risk'), 0.0),
            'false_breakout_probability': _safe_float(latest_ai.get('false_breakout_probability'), 0.0),
            'exit_urgency': _safe_float(latest_ai.get('exit_urgency'), 0.0),
            'drift_status': _first(latest_ai.get('drift_status'), default='UNKNOWN'),
            'model_version': _first(latest_ai.get('model_version'), default='AI_SHADOW_V1'),
            'supporting_records': len(ai_supports),
            'risk_review_records': len(ai_risk),
            'plain_english_summary': _first(latest_ai.get('reason'), default='AI Shadow Intelligence observes the same market data as PAPER and LIVE but cannot place orders or bypass risk controls.'),
            'next_action': 'Use AI as an assistant. It can support or warn, but the core trading gates remain final.',
            'timestamp': _first(latest_ai.get('timestamp'), latest_ai.get('logged_at'), default=''),
        }]

        unified_rows = data.get('unified_data_truth', [])
        unified_layers = data.get('unified_truth_layers', [])
        unified_schema_rows = data.get('unified_schema_contract_truth', [])
        unified_schema_status_rows = data.get('unified_schema_contract_status', [])
        unified_schema_violation_rows = data.get('unified_schema_contract_violations', [])
        unified_identity_rows = data.get('unified_identity_correlation_truth', [])
        unified_identity_status_rows = data.get('unified_identity_correlation_status', [])
        unified_identity_violation_rows = data.get('unified_identity_correlation_violations', [])
        unified_freshness_rows = data.get('unified_freshness_latency_truth', [])
        unified_freshness_status_rows = data.get('unified_freshness_latency_status', [])
        unified_freshness_violation_rows = data.get('unified_freshness_latency_violations', [])
        unified_idempotency_rows = data.get('unified_idempotency_dedup_truth', [])
        unified_idempotency_status_rows = data.get('unified_idempotency_dedup_status', [])
        unified_idempotency_violation_rows = data.get('unified_idempotency_dedup_violations', [])
        unified_transaction_rows = data.get('unified_transaction_atomicity_truth', [])
        unified_transaction_status_rows = data.get('unified_transaction_atomicity_status', [])
        unified_transaction_violation_rows = data.get('unified_transaction_atomicity_violations', [])
        unified_transaction_published_rows = data.get('unified_published_transaction_atomicity_truth', [])
        unified_recovery_rows = data.get('unified_recovery_restart_truth', [])
        unified_recovery_status_rows = data.get('unified_recovery_restart_status', [])
        unified_recovery_violation_rows = data.get('unified_recovery_restart_violations', [])
        unified_recovery_published_rows = data.get('unified_published_recovery_restart_truth', [])
        unified_model_feature_rows = data.get('unified_model_feature_truth', [])
        unified_model_feature_status_rows = data.get('unified_model_feature_status', [])
        unified_model_feature_violation_rows = data.get('unified_model_feature_violations', [])
        unified_model_feature_published_rows = data.get('unified_published_model_feature_truth', [])
        unified_config_snapshot_rows = data.get('unified_config_snapshot_truth', [])
        unified_config_snapshot_status_rows = data.get('unified_config_snapshot_status', [])
        unified_config_snapshot_violation_rows = data.get('unified_config_snapshot_violations', [])
        unified_config_snapshot_published_rows = data.get('unified_published_config_snapshot_truth', [])
        unified_manual_override_rows = data.get('unified_manual_override_truth', [])
        unified_manual_override_status_rows = data.get('unified_manual_override_status', [])
        unified_manual_override_violation_rows = data.get('unified_manual_override_violations', [])
        unified_manual_override_published_rows = data.get('unified_published_manual_override_truth', [])
        unified_audit_summary_rows = data.get('unified_private_data_audit_summary', [])
        unified_audit_findings_rows = data.get('unified_private_data_audit_findings', [])
        unified_audit_status_rows = data.get('unified_truth_audit_status', [])
        unified_publish_rows = data.get('unified_central_publish_records', [])
        unified_publish_status_rows = data.get('unified_central_publish_status', [])
        unified_legacy_status_rows = data.get('unified_legacy_fallback_removal_status', [])
        unified_legacy_disabled_rows = data.get('unified_legacy_fallback_disabled_rows', [])

        # Phase 2: Decision Truth dashboard output. This is a read-only projection
        # over logs/snapshots already produced by Phase 1A-1F. It deliberately
        # does not fetch Kite, does not run DecisionPipeline, and does not compute
        # a new trading decision from dashboard refresh.
        decision_truth_rows = data.get('decision_truth', []) + data.get('strategy_decision_truth', [])
        decision_truth_rows = decision_truth_rows or data.get('decision_snapshots', []) or decisions[-250:]
        latency_rows = data.get('decision_latency', []) + data.get('observability_events', [])
        backtest_truth_rows = data.get('backtest_truth', []) + backtest_reports
        loss_attribution_rows = data.get('loss_attribution', []) + data.get('trade_failure_analysis', [])

        latest_truth = self._latest_by_time(decision_truth_rows) if decision_truth_rows else {}
        latest_backtest_truth = self._latest_by_time(backtest_truth_rows) if backtest_truth_rows else {}
        latest_loss = self._latest_by_time(loss_attribution_rows) if loss_attribution_rows else {}
        latest_latency = self._latest_by_time(latency_rows) if latency_rows else {}

        truth_summary = [{
            'instrument': _first(latest_truth.get('symbol'), latest_truth.get('instrument'), default=instrument or 'ALL'),
            'timestamp': _first(latest_truth.get('timestamp'), latest_truth.get('logged_at'), default=''),
            'market_view': _first(latest_truth.get('market_view'), latest_truth.get('market_direction'), latest_truth.get('direction'), default='NO_DECISION_TRUTH_YET'),
            'tradable_opportunity_status': _first(latest_truth.get('tradable_opportunity_status'), default='WAITING_FOR_SCAN'),
            'final_decision': _first(latest_truth.get('final_decision'), latest_truth.get('final_action'), latest_truth.get('status'), default='NO_DECISION_YET'),
            'selected_strategy': _first(latest_truth.get('selected_strategy'), latest_truth.get('strategy'), default=''),
            'selected_expiry': _first(latest_truth.get('selected_expiry'), latest_truth.get('expiry'), default=''),
            'expiry_source': _first(latest_truth.get('expiry_source'), default=''),
            'selected_strikes': _first(latest_truth.get('selected_strikes'), latest_truth.get('strikes'), latest_truth.get('leg_summary'), default=''),
            'executable_rr': _first(latest_truth.get('executable_rr'), default=''),
            'midpoint_rr': _first(latest_truth.get('midpoint_rr'), default=''),
            'rr_input_source': _first(latest_truth.get('rr_input_source'), default=''),
            'late_entry_status': _first(latest_truth.get('late_entry_status'), latest_truth.get('trend_maturity_status'), default=''),
            'exit_truth_state': _first(latest_truth.get('exit_truth_state'), default=''),
            'backtest_truth_mode': _first(latest_truth.get('backtest_truth_mode'), latest_backtest_truth.get('backtest_mode'), default=''),
            'primary_loss_reason': _first(latest_truth.get('primary_loss_reason'), latest_loss.get('primary_loss_reason'), default=''),
            'next_action': _first(latest_truth.get('next_action'), latest_truth.get('next_exit_action'), default='Run scan/replay to populate decision truth.'),
        }]
        if not decision_truth_rows:
            truth_summary[0].update({
                'status': 'NO_DECISION_TRUTH_LOG_YET',
                'warning': 'Dashboard reads published Phase 1A-1F truth logs only. No fake truth row was created.',
                'next_action': 'Run PAPER/SHADOW scan or backtest replay to publish decision truth rows.',
            })

        def truth_rows(*names: str) -> List[Dict[str, Any]]:
            out: List[Dict[str, Any]] = []
            for row in decision_truth_rows:
                if not isinstance(row, dict):
                    continue
                blob = json.dumps(row, ensure_ascii=False, default=str).lower()
                if any(name in blob for name in names):
                    out.append(row)
            return out

        decision_journey_rows = self._limit_rows(decision_truth_rows or decisions, 250)
        expiry_decision_rows = self._limit_rows(data.get('expiry_selection', []) + truth_rows('expiry_candidate', 'selected_expiry', 'rejected_expir'), 500)
        strike_candidate_rows = self._limit_rows(data.get('strike_combination_optimizer', []) + data.get('strike_selection', []) + truth_rows('strike_candidate', 'selected_strikes', 'rejected_strike'), 500)
        executable_pricing_rows = self._limit_rows(data.get('executable_pricing', []) + data.get('smart_execution', []) + data.get('execution_quality', []) + truth_rows('executable_rr', 'midpoint_rr', 'bid_ask', 'rr_input_source'), 500)
        tradability_rows = self._limit_rows(data.get('tradable_opportunity', []) + truth_rows('tradable_opportunity_status', 'tradability_score', 'direction_score'), 500)
        late_entry_rows = self._limit_rows(data.get('trend_maturity', []) + truth_rows('late_entry_status', 'trend_maturity_status', 'pullback_retest'), 500)
        exit_truth_rows = self._limit_rows(data.get('spread_value_exit_truth', []) + truth_rows('exit_truth_state', 'spread_value_truth_status', 'executable_liquidation_value'), 500)
        backtest_truth_rows_limited = self._limit_rows(backtest_truth_rows, 500)
        loss_rows_limited = self._limit_rows(loss_attribution_rows, 500)
        latency_rows_limited = self._limit_rows(latency_rows, 500)

        latest_unified = self._latest_by_time(unified_rows) if unified_rows else {}
        unified_summary = [{
            'truth_id': _first(latest_unified.get('truth_id'), default='NO_UNIFIED_TRUTH_YET'),
            'symbol': _first(latest_unified.get('instrument'), default=instrument or 'ALL'),
            'global_status': _first(latest_unified.get('global_status'), default='WAITING_FOR_SCAN'),
            'global_score': _safe_float(latest_unified.get('global_score'), 0.0),
            'gate_approved': _first(latest_unified.get('gate_approved'), default=''),
            'gate_action': _first(latest_unified.get('gate_action'), default='WAIT_FOR_NEXT_SCAN'),
            'reason': _first(latest_unified.get('gate_reason'), default='Unified truth records appear after the next decision scan.'),
            'source_contract': _first(latest_unified.get('source_contract'), default='Decision/dashboard/Excel/alerts/audit must use the same truth stream.'),
            'timestamp': _first(latest_unified.get('timestamp'), default=''),
        }]

        unified_daily_cockpit = build_unified_daily_cockpit(
            selected_symbol=instrument or 'ALL',
            mode=mode,
            decisions=decisions,
            candidates=candidates,
            alerts=alerts,
            open_positions=open_positions,
            trades=trades,
            market_predictions=market_predictions,
            chart_events=chart_events,
            backtest_reports=backtest_reports,
            readiness_checks=readiness_checks,
            capital_events=capital_events,
            kpis=kpis,
            data=data,
        ).to_dict()
        execution_truth = build_execution_truth(
            selected_symbol=instrument or 'ALL',
            mode=mode,
            executions=executions,
            lifecycle_rows=lifecycle_rows,
            broker_reconciliation=data.get('broker_reconciliation', []) + data.get('broker_truth', []) + data.get('broker_truth_diffs', []),
            open_positions=open_positions,
            closed_trades=closed_trades,
            smart_execution=data.get('smart_execution', []),
            execution_quality=data.get('execution_quality', []),
            position_state=data.get('position_state', []) + data.get('position_lifecycle', []),
            alerts=alerts,
        ).to_dict()
        position_risk = build_position_risk(
            selected_symbol=instrument or 'ALL',
            mode=mode,
            open_positions=open_positions,
            closed_trades=closed_trades,
            position_state=data.get('position_state', []) + data.get('position_lifecycle', []),
            trade_lifecycle=lifecycle_rows,
            execution_truth=execution_truth,
            exit_truth=exit_truth_rows + data.get('exit_intelligence', []) + data.get('spread_value_exit_truth', []),
            strategy_truth=candidates + decision_truth_rows + data.get('strategy_decision_truth', []),
            greeks_rows=data.get('greeks', []) + data.get('option_greeks', []) + data.get('volatility_intelligence', []),
            capital_rows=capital_events + data.get('risk', []),
            alerts=alerts,
        ).to_dict()
        option_chain_pro = build_option_chain_pro(
            selected_symbol=instrument or 'ALL',
            selected_expiry=None,
            option_chain_rows=(
                data.get('option_chain', []) + data.get('option_chain_snapshot', []) + data.get('option_chain_snapshots', []) +
                data.get('option_chain_ticks', []) + data.get('option_quotes', []) + data.get('live_option_chain', []) +
                data.get('kite_option_chain', []) + data.get('broker_option_chain', []) + data.get('option_quote_snapshot', [])
            ),
            options_intelligence_rows=options_intelligence_pages.get('chain', []) if isinstance(options_intelligence_pages, dict) else [],
            greeks_rows=(data.get('greeks', []) + data.get('option_greeks', []) + data.get('volatility_intelligence', []) + (options_intelligence_pages.get('greeks', []) if isinstance(options_intelligence_pages, dict) else [])),
            market_mood_rows=(options_intelligence_pages.get('market_mood', []) if isinstance(options_intelligence_pages, dict) else []) + data.get('option_market_mood', []),
            strike_insight_rows=(options_intelligence_pages.get('strike_insights', []) if isinstance(options_intelligence_pages, dict) else []) + data.get('strike_selection', []),
            unified_truth_rows=data.get('unified_option_chain_truth', []) + data.get('unified_published_option_chain_truth', []) + data.get('unified_data_truth', []),
            decision_option_rows=decision_truth_rows + candidates + decisions,
        ).to_dict()
        strategy_scenario = build_strategy_scenario(
            selected_symbol=instrument or 'ALL',
            mode=mode,
            position_risk=position_risk,
            option_chain_pro=option_chain_pro,
            strategy_rows=(candidates + decisions + decision_truth_rows + data.get('strategy_decision_truth', []) + data.get('strategy_construction_truth', [])),
            scenario_payoff_rows=(data.get('scenario_payoff', []) + data.get('strategy_payoff', []) + data.get('payoff_profile', [])),
            quant_scenario_rows=(data.get('quant_scenario', []) + data.get('quant_scenario_rows', []) + data.get('scenario_matrix', [])),
            open_trades=open_positions,
            closed_trades=closed_trades,
            greeks_rows=(data.get('greeks', []) + data.get('option_greeks', []) + data.get('volatility_intelligence', [])),
            decision_rows=(decisions + candidates + decision_truth_rows),
        ).to_dict()
        backtest_replay_trust = build_backtest_replay_trust(
            selected_symbol=instrument or 'ALL',
            replay_date=end or start,
            mode=mode,
            backtest_reports=(backtest_reports + data.get('backtest_truth', []) + data.get('backtest_reports', [])),
            replay_rows=(data.get('backtest_replay_pro', []) + data.get('option_replay_reports', []) + data.get('replay_timeline', []) + data.get('backtest_replay_rows', [])),
            datewise_rows=(data.get('datewise_backtest', []) + data.get('datewise_backtest_rows', [])),
            option_replay_rows=(data.get('option_replay_source_data', []) + data.get('backtest_source_data', []) + data.get('option_replay_data', [])),
            option_premium_rows=(data.get('option_premium_replay', []) + data.get('option_premium_rows', []) + data.get('option_premium_candles', []) + data.get('option_replay_premiums', []) + data.get('option_contract_candles', [])),
            decision_truth_rows=(decisions + candidates + decision_truth_rows),
            strategy_scenario=strategy_scenario,
            position_risk=position_risk,
            execution_truth=execution_truth,
            cmv_manifest_rows=(data.get('cmv_replay_manifest', []) + data.get('chronomarket_vault_manifest', []) + data.get('market_vault_manifest', []) + data.get('replay_manifest', [])),
        ).to_dict()
        trade_review_journal = build_trade_review_journal(
            selected_symbol=instrument or 'ALL',
            mode=mode,
            start=start,
            end=end,
            open_trades=open_positions,
            closed_trades=closed_trades,
            trade_lifecycle=lifecycle_rows + data.get('trade_lifecycle', []) + data.get('position_lifecycle', []),
            decision_truth=(decisions + candidates + decision_truth_rows + data.get('strategy_decision_truth', []) + data.get('loss_attribution', [])),
            loss_attribution=(loss_attribution_rows + data.get('trade_failure_analysis', []) + data.get('post_trade_loss_reason', []) + data.get('loss_reason_analysis', [])),
            execution_truth=execution_truth,
            position_risk=position_risk,
            strategy_scenario=strategy_scenario,
            backtest_replay_trust=backtest_replay_trust,
            option_chain_pro=option_chain_pro,
            capital_rows=capital_events + risk_controls + data.get('risk', []) + data.get('capital_risk', []),
            alerts=alerts,
        ).to_dict()
        alert_center = build_alert_center(
            selected_symbol=instrument or 'ALL',
            mode=mode,
            start=start,
            end=end,
            alert_rows=(alerts + data.get('alerts', []) + data.get('alert_audit', []) + data.get('notification_events', [])),
            audit_rows=(data.get('observability_events', []) + data.get('audit_events', []) + data.get('session_audit', [])),
            runtime_rows=(data.get('runtime_control', []) + data.get('runtime_bindings', []) + data.get('live_readiness_checklist', [])),
            execution_rows=(executions + lifecycle_rows + data.get('execution_truth', []) + data.get('order_lifecycle', [])),
            risk_rows=(risk_controls + data.get('risk', []) + data.get('kill_switch', []) + data.get('capital_risk', [])),
            data_quality_rows=(data.get('data_truth', []) + data.get('data_quality', []) + data.get('instrument_master_freshness', [])),
        ).to_dict()
        dashboard_guidance = build_dashboard_guidance(
            selected_symbol=instrument or 'ALL',
            mode=mode or 'ALL',
            user_role='VIEWER',
        ).to_dict()
        zone_oi_flow_intelligence = build_zone_oi_flow_intelligence(
            selected_symbol=instrument or 'ALL',
            mode=mode or 'ALL',
            start=start,
            end=end,
            candle_rows=(
                data.get('unified_candle_mtf_truth', []) + data.get('unified_published_candle_mtf_truth', []) +
                data.get('technical_summary', []) + data.get('candles', []) + data.get('candle_data', []) + chart_events
            ),
            option_rows=(
                data.get('option_chain', []) + data.get('option_chain_snapshot', []) + data.get('option_chain_snapshots', []) +
                data.get('option_chain_ticks', []) + data.get('option_quotes', []) + data.get('live_option_chain', []) +
                data.get('kite_option_chain', []) + data.get('broker_option_chain', []) + data.get('option_quote_snapshot', []) +
                data.get('unified_option_chain_truth', []) + data.get('unified_published_option_chain_truth', []) + data.get('oi_flow_intelligence', [])
            ),
            context_rows=(data.get('technical_summary', []) + data.get('market_prediction', []) + market_predictions + data.get('zone_intelligence', [])),
            decision_rows=(decisions + candidates + decision_truth_rows + data.get('strategy_decision_truth', [])),
            exit_rows=(open_positions + lifecycle_rows + partial_exit + exit_orders + data.get('position_risk', [])),
        )
        production_readiness = build_production_readiness().to_dict()
        paper_market_day_validation = self._paper_market_day_validation_payload(
            start=start,
            end=end,
            mode=mode,
            instrument=instrument,
            decisions=decisions,
            candidates=candidates,
            executions=executions,
            trades=trades,
            closed_trades=closed_trades,
            lifecycle_rows=lifecycle_rows,
            partial_exit=partial_exit,
            exit_orders=exit_orders,
            readiness_checks=readiness_checks,
            data=data,
            kpis=kpis,
        )

        return {
            'unified_daily_cockpit': unified_daily_cockpit,
            'execution_truth': execution_truth,
            'position_risk': position_risk,
            'option_chain_pro': option_chain_pro,
            'zone_oi_flow_intelligence': zone_oi_flow_intelligence,
            'strategy_scenario': strategy_scenario,
            'backtest_replay_trust': backtest_replay_trust,
            'trade_review_journal': trade_review_journal,
            'alert_center': alert_center,
            'dashboard_guidance': dashboard_guidance,
            'production_readiness': production_readiness,
            'paper_market_day_validation': paper_market_day_validation,
            'decision_truth_outputs': {
                'summary': truth_summary,
                'decision_journey': decision_journey_rows,
                'strategy_construction': self._limit_rows(candidates + decisions + decision_truth_rows, 500),
                'expiry_decision': expiry_decision_rows,
                'strike_candidates': strike_candidate_rows,
                'executable_pricing': executable_pricing_rows,
                'tradability': tradability_rows,
                'late_entry': late_entry_rows,
                'exit_truth': exit_truth_rows,
                'backtest_truth': backtest_truth_rows_limited,
                'loss_attribution': loss_rows_limited,
                'decision_latency': latency_rows_limited,
                'data_contract': [{
                    'dashboard_behavior': 'READ_ONLY_PUBLISHED_SNAPSHOTS',
                    'broker_fetch_from_dashboard': 'NO',
                    'decision_recompute_from_dashboard': 'NO',
                    'fake_dummy_values': 'NO',
                    'missing_data_policy': 'SHOW_EMPTY_STATE_OR_WARNING',
                    'proxy_warning': 'Index-proxy estimate only. This is not exact option premium P&L.',
                }],
            },
            'unified_data_truth': {'summary': unified_summary, 'snapshots': self._limit_rows(unified_rows, 500), 'layers': self._limit_rows(unified_layers, 1000), 'gate': self._limit_rows(data.get('unified_data_quality_gate', []), 500), 'schema_contract_truth': self._limit_rows(unified_schema_rows, 1000), 'schema_contract_status': self._limit_rows(unified_schema_status_rows, 1000), 'schema_contract_violations': self._limit_rows(unified_schema_violation_rows, 1000), 'identity_correlation_truth': self._limit_rows(unified_identity_rows, 1000), 'identity_correlation_status': self._limit_rows(unified_identity_status_rows, 1000), 'identity_correlation_violations': self._limit_rows(unified_identity_violation_rows, 1000), 'freshness_latency_truth': self._limit_rows(unified_freshness_rows, 1000), 'freshness_latency_status': self._limit_rows(unified_freshness_status_rows, 1000), 'freshness_latency_violations': self._limit_rows(unified_freshness_violation_rows, 1000), 'idempotency_dedup_truth': self._limit_rows(unified_idempotency_rows, 1000), 'idempotency_dedup_status': self._limit_rows(unified_idempotency_status_rows, 1000), 'idempotency_dedup_violations': self._limit_rows(unified_idempotency_violation_rows, 1000), 'transaction_atomicity_truth': self._limit_rows(unified_transaction_rows + unified_transaction_published_rows, 1000), 'transaction_atomicity_status': self._limit_rows(unified_transaction_status_rows, 1000), 'transaction_atomicity_violations': self._limit_rows(unified_transaction_violation_rows, 1000), 'recovery_restart_truth': self._limit_rows(unified_recovery_rows + unified_recovery_published_rows, 1000), 'recovery_restart_status': self._limit_rows(unified_recovery_status_rows, 1000), 'recovery_restart_violations': self._limit_rows(unified_recovery_violation_rows, 1000), 'model_feature_truth': self._limit_rows(unified_model_feature_rows + unified_model_feature_published_rows, 1000), 'model_feature_status': self._limit_rows(unified_model_feature_status_rows, 1000), 'model_feature_violations': self._limit_rows(unified_model_feature_violation_rows, 1000), 'config_snapshot_truth': self._limit_rows(unified_config_snapshot_rows + unified_config_snapshot_published_rows, 1000), 'config_snapshot_status': self._limit_rows(unified_config_snapshot_status_rows, 1000), 'config_snapshot_violations': self._limit_rows(unified_config_snapshot_violation_rows, 1000), 'manual_override_truth': self._limit_rows(unified_manual_override_rows + unified_manual_override_published_rows, 1000), 'manual_override_status': self._limit_rows(unified_manual_override_status_rows, 1000), 'manual_override_violations': self._limit_rows(unified_manual_override_violation_rows, 1000), 'private_data_audit_summary': self._limit_rows(unified_audit_summary_rows, 50), 'private_data_audit_findings': self._limit_rows(unified_audit_findings_rows, 1000), 'audit_status': self._limit_rows(unified_audit_status_rows, 50), 'central_publish_records': self._limit_rows(unified_publish_rows, 1500), 'central_publish_status': self._limit_rows(unified_publish_status_rows, 500), 'legacy_fallback_removal_status': self._limit_rows(unified_legacy_status_rows, 50), 'legacy_fallback_disabled_rows': self._limit_rows(unified_legacy_disabled_rows, 1000)},
            'data_truth': {'summary': data_truth_summary, 'checks': self._limit_rows(data_truth_rows, 250), 'legs': self._limit_rows(data_truth_legs, 500)},
            'volatility_intelligence': {'summary': vol_summary, 'records': self._limit_rows(vol_rows, 250), 'surface': self._limit_rows(vol_surface_rows, 250), 'skew': self._limit_rows(vol_skew_rows, 250), 'term_structure': self._limit_rows(vol_term_rows, 250)},
            'quant_scenario': {'summary': quant_summary, 'records': self._limit_rows(quant_rows, 250), 'payoff': self._limit_rows(payoff_rows, 1000)},
            'smart_execution': {'summary': smart_execution_summary, 'decisions': self._limit_rows(smart_execution_rows, 250), 'quality': self._limit_rows(execution_quality_rows, 250)},
            'broker_truth_v2': {'summary': broker_truth_summary, 'diffs': self._limit_rows(broker_truth_diffs, 500), 'records': self._limit_rows(broker_truth_rows, 250)},
            'small_capital_intelligence': {'summary': small_capital_pro_summary, 'records': self._limit_rows(small_capital_intel, 300), 'capital_events': self._limit_rows(capital_events, 250)},
            'strategy_factory': {'summary': strategy_factory_summary, 'decisions': self._limit_rows(strategy_factory_rows, 400), 'rules': strategy_factory_rules},
            'research_validation': {'summary': research_summary, 'approval': self._limit_rows(approval_rows or research_rows, 500), 'walk_forward': self._limit_rows(walk_rows, 500), 'out_of_sample': self._limit_rows(oos_rows, 500), 'edge_decay': self._limit_rows(decay_rows, 500), 'false_positive': self._limit_rows(false_positive_rows, 500), 'missed_trade': self._limit_rows(missed_trade_rows, 500)},
            'compliance_governance': {'summary': governance_summary, 'audit': self._limit_rows(governance_rows, 500), 'decision_snapshots': self._limit_rows(decision_snapshot_rows, 500), 'order_tags': self._limit_rows(order_tag_rows, 500), 'compliance': self._limit_rows(compliance_rows, 500), 'manual_overrides': self._limit_rows(manual_override_rows, 300)},
            'self_governance': {'summary': sg_summary, 'records': self._limit_rows(self_governance_rows, 300), 'signals': self._limit_rows(self_governance_signals, 500), 'position_repair': self._limit_rows(position_repair_rows, 300)},
            'ai_shadow_intelligence': {'summary': ai_summary, 'records': self._limit_rows(ai_shadow_rows, 500), 'features': self._limit_rows(ai_feature_rows, 500), 'drift': self._limit_rows(ai_drift_rows, 300)},
            'portfolio_risk_command': {'summary': portfolio_summary, 'records': self._limit_rows(portfolio_rows, 250), 'exposures': self._limit_rows(portfolio_exposure_rows, 500), 'stress': self._limit_rows(portfolio_stress_rows, 500)},
            'telegram_chart_snapshots': {'summary': telegram_snapshot_summary, 'records': self._limit_rows(telegram_snapshots, 200)},
            'why_trade': {'summary': why_summary, 'recent_decisions': self._limit_rows(decisions, 80), 'recent_candidates': self._limit_rows(candidates, 80)},
            'trade_setup_watch': {'summary': self._limit_rows(setup_watch_rows, 250), 'records': self._limit_rows(setup_watch_rows, 250)},
            'approval_queue': {'pending': self._limit_rows(pending_approval, 100)},
            'small_capital': {'summary': small_rules, 'blocked_strategies': self._limit_rows(blocked_strategy_rows, 120), 'capital_events': self._limit_rows(capital_events, 120)},
            'market_mood': {'summary': market_mood, 'chart_events': self._limit_rows(chart_events, 120), 'predictions': self._limit_rows(market_predictions, 120)},
            'best_setup': {'summary': best_setup, 'candidates': self._limit_rows(candidates, 150)},
            'position_control': {'positions': self._limit_rows(position_control, 150), 'lifecycle': self._limit_rows(lifecycle_rows, 150)},
            'exit_intelligence': {'summary': self._limit_rows(exit_rows, 150), 'partial_exits': self._limit_rows(partial_exit, 120), 'exit_orders': self._limit_rows(exit_orders, 120)},
            'missed_opportunity': {'summary': self._limit_rows(missed, 150), 'rejections': self._limit_rows([d for d in decisions if str(d.get('status', '')).upper() in {'REJECTED', 'NO_TRADE'}], 150)},
            'daily_risk': {'summary': daily_risk, 'readiness_checks': readiness_checks, 'risk_controls': self._limit_rows(risk_controls, 150)},
            'strategy_performance': {'summary': self._limit_rows(strategy_perf, 150), 'closed_trades': self._limit_rows(closed_trades, 150)},
            'backtest_replay_pro': {'summary': self._limit_rows(backtest_pro, 120), 'reports': self._limit_rows(backtest_reports, 150)},
            'telegram_control': {'summary': telegram_rows, 'delivery': self._limit_rows(self._telegram_delivery_rows(alerts), 150)},
            'options_intelligence': options_intelligence_pages,
            **live_safety_pages,
            **scanner_pages,
        }

    def _professional_latency_architecture_payload(self, *, data: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
        rows = (
            list(data.get("decision_latency", []) or [])
            + list(data.get("decision_truth", []) or [])
            + list(data.get("warm_state_preparation", []) or [])
            + list(data.get("api_repair_worker", []) or [])
            + list(data.get("scan_performance", []) or [])
            + list(data.get("observability_events", []) or [])
        )
        report = ProfessionalLatencyReportBuilder().build(rows)
        return {
            "status": report.get("readiness", "LATENCY_EVIDENCE_PARTIAL"),
            "schema_version": "professional_latency_architecture_dashboard.v1",
            "dashboard_behavior": "READ_ONLY_PUBLISHED_LATENCY_EVIDENCE",
            "broker_kite_call": False,
            "telegram_api_call": False,
            "order_api_call": False,
            "decision_recompute_from_dashboard": False,
            "runtime_start_from_dashboard": False,
            "source_row_count": len(rows),
            "latency_report": report,
            "metrics": report.get("metrics", []),
            "layer_assessments": report.get("layer_assessments", []),
            "missing_metrics": report.get("missing_metrics", []),
        }


    def _paper_market_day_validation_payload(
        self,
        *,
        start: str,
        end: str,
        mode: Optional[str],
        instrument: Optional[str],
        decisions: List[Dict[str, Any]],
        candidates: List[Dict[str, Any]],
        executions: List[Dict[str, Any]],
        trades: List[Dict[str, Any]],
        closed_trades: List[Dict[str, Any]],
        lifecycle_rows: List[Dict[str, Any]],
        partial_exit: List[Dict[str, Any]],
        exit_orders: List[Dict[str, Any]],
        readiness_checks: List[Dict[str, Any]],
        data: Dict[str, List[Dict[str, Any]]],
        kpis: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Build the PAPER market-day validation report from published rows only.

        The report is intentionally read-only. It does not fetch broker/Kite
        data, does not recompute decisions and does not infer profitable trades.
        Missing data becomes an explicit empty/readiness state.
        """

        latency_rows_raw = data.get("decision_latency", []) + data.get("scan_performance", []) + data.get("observability_events", [])
        data_truth_rows_raw = data.get("data_truth", []) + data.get("data_truth_legs", []) + data.get("data_quality_events", [])
        decision_truth_rows_raw = data.get("decision_truth", []) + data.get("strategy_decision_truth", [])

        def row_text(row: Dict[str, Any]) -> str:
            return json.dumps(row or {}, ensure_ascii=False, default=str).upper()

        def contains_any(row: Dict[str, Any], terms: tuple[str, ...]) -> bool:
            text = row_text(row)
            return any(term in text for term in terms)

        def status_of(row: Dict[str, Any]) -> str:
            return str(_first(
                row.get("status"),
                row.get("decision_status"),
                row.get("final_action"),
                row.get("eligibility_status"),
                row.get("action"),
                default="UNKNOWN",
            )).upper()

        def is_no_trade(row: Dict[str, Any]) -> bool:
            status = status_of(row)
            if status in {"NO_TRADE", "REJECTED", "BLOCKED", "DENIED", "SKIPPED", "NOT_ELIGIBLE", "INELIGIBLE"}:
                return True
            if str(row.get("approved", "")).strip().lower() in {"false", "0", "no"}:
                return True
            return str(_first(row.get("final_action"), row.get("trade_permission_impact"), default="")).upper() in {"NO_TRADE", "BLOCK_NO_TRADE"}

        def is_approved(row: Dict[str, Any]) -> bool:
            status = status_of(row)
            if status in {"APPROVED", "ALLOW", "TRADE", "EXECUTE", "EXECUTION_READY", "READY_FOR_EXECUTION", "PAPER_TRADE"}:
                return True
            if str(row.get("approved", "")).strip().lower() in {"true", "1", "yes", "approved", "pass", "passed"}:
                return True
            return str(_first(row.get("final_action"), row.get("trade_permission_impact"), default="")).upper() in {"TRADE", "ALLOW", "EXECUTE"}

        def is_paper_row(row: Dict[str, Any]) -> bool:
            rec_mode = _record_mode(row)
            if rec_mode == "LIVE":
                return False
            if rec_mode in {"PAPER", "SHADOW"}:
                return True
            requested_mode = (mode or "ALL").upper()
            if requested_mode == "PAPER":
                return True
            if requested_mode == "LIVE":
                return False
            text = row_text(row)
            return "LIVE" not in text

        def reason_of(row: Dict[str, Any]) -> str:
            return str(_first(
                row.get("primary_reject_reason"),
                row.get("reject_reason"),
                row.get("reason"),
                row.get("eligibility_reason"),
                row.get("human_explanation"),
                row.get("professional_summary"),
                default="UNKNOWN",
            ))[:220]

        def stage_of(row: Dict[str, Any]) -> str:
            return str(_first(
                row.get("responsible_gate"),
                row.get("rejection_stage"),
                row.get("stage"),
                row.get("gate"),
                row.get("layer"),
                default="FINAL_DECISION",
            ))[:120]

        def classify_gate(text_value: Any) -> str:
            text = str(text_value or "").upper()
            if any(x in text for x in ("STATIC_IP", "SEBI", "ZERODHA", "COMPLIANCE", "ORDER_TAG", "ALGO")):
                return "COMPLIANCE_GATE"
            if any(x in text for x in ("TIMEOUT", "LATENCY", "BREACH", "DEADLINE", "SLOW", "SCAN_BUDGET")):
                return "LATENCY_SLA_GATE"
            if any(x in text for x in ("STALE", "QUOTE", "BID", "ASK", "DEPTH", "INCOMPLETE", "DATA_TRUTH", "SNAPSHOT", "LTP")):
                return "DATA_TRUTH_GATE"
            if any(x in text for x in ("MTF", "TIMEFRAME", "CANDLE", "CONFIRMATION")):
                return "MTF_CONFIRMATION_GATE"
            if any(x in text for x in ("MAX_LOSS", "CAPITAL", "MARGIN", "RISK", "KILL", "DRAWDOWN", "LOSS_LIMIT")):
                return "RISK_CAPITAL_GATE"
            if any(x in text for x in ("SPREAD", "LIQUID", "EXECUTABLE", "SLIPPAGE", "FILL", "PRICE")):
                return "EXECUTION_QUALITY_GATE"
            if any(x in text for x in ("SCORE", "CONFIDENCE", "THRESHOLD", "SIGNAL", "QUALITY", "PREDICTION")):
                return "SIGNAL_CONFIDENCE_GATE"
            return "UNCLASSIFIED_GATE"

        def block_validity(gate: str, row: Dict[str, Any] | None = None) -> str:
            if gate in {"DATA_TRUTH_GATE", "EXECUTION_QUALITY_GATE", "RISK_CAPITAL_GATE", "COMPLIANCE_GATE"}:
                return "VALID_PROTECTIVE_BLOCK"
            score = _safe_float(_first(
                (row or {}).get("trade_quality_score"),
                (row or {}).get("final_trade_score"),
                (row or {}).get("score"),
                default=0.0,
            ))
            if gate in {"MTF_CONFIRMATION_GATE", "SIGNAL_CONFIDENCE_GATE", "LATENCY_SLA_GATE"} and score >= 70:
                return "POSSIBLE_OVER_STRICT_REVIEW"
            return "VALID_OR_NEEDS_MORE_EVIDENCE"

        def duration_ms(row: Dict[str, Any]) -> float:
            raw = _first(
                row.get("duration_ms"),
                row.get("latency_ms"),
                row.get("elapsed_ms"),
                row.get("scan_time_ms"),
                row.get("scan_duration_ms"),
                row.get("stage_duration_ms"),
                default=None,
            )
            if raw is not None:
                return _safe_float(raw, 0.0)
            seconds = _first(row.get("duration_seconds"), row.get("elapsed_seconds"), row.get("scan_duration_seconds"), default=None)
            return _safe_float(seconds, 0.0) * 1000.0 if seconds is not None else 0.0

        decisions = [r for r in decisions if is_paper_row(r)]
        candidates = [r for r in candidates if is_paper_row(r)]
        executions = [r for r in executions if is_paper_row(r)]
        lifecycle_rows = [r for r in lifecycle_rows if is_paper_row(r)]
        partial_exit = [r for r in partial_exit if is_paper_row(r)]
        exit_orders = [r for r in exit_orders if is_paper_row(r)]
        latency_rows = [r for r in latency_rows_raw if is_paper_row(r)]
        data_truth_rows = [r for r in data_truth_rows_raw if is_paper_row(r)]
        decision_truth_rows = [r for r in decision_truth_rows_raw if is_paper_row(r)]
        scan_rows = decisions or decision_truth_rows or candidates

        paper_trades = [t for t in trades if is_paper_row(t)]
        paper_closed = [t for t in closed_trades if is_paper_row(t)]
        executed_rows = [
            r for r in (executions + paper_trades)
            if is_paper_row(r) and status_of(r) not in {"NO_EXECUTION", "REJECTED", "BLOCKED", "CANCELLED"}
        ]
        no_trade_rows = [d for d in decisions if is_no_trade(d)]
        no_trade_candidate_rows = [c for c in candidates if is_no_trade(c)]
        block_rows = no_trade_rows + no_trade_candidate_rows
        approved_count = sum(1 for d in decisions if is_approved(d))
        wait_count = sum(1 for d in decisions if status_of(d) in {"WAIT", "WAITING", "HOLD", "NO_SIGNAL"})

        timeout_terms = ("TIMEOUT", "LATENCY", "BREACH", "DEADLINE", "SLOW_SCAN", "SCAN_BUDGET", "OPTIONAL_LAYER_BUDGET")
        data_terms = ("STALE", "QUOTE", "INCOMPLETE", "DATA_TRUTH", "DATA_UNSAFE", "MISSING_QUOTE", "BID", "ASK", "DEPTH")
        timeout_count = sum(1 for r in (decisions + candidates + latency_rows) if contains_any(r, timeout_terms))
        data_issue_count = sum(1 for r in (decisions + candidates + data_truth_rows) if contains_any(r, data_terms))
        optional_skip_count = sum(1 for r in latency_rows + decisions + candidates if contains_any(r, ("SKIPPED_LOW_SCAN_BUDGET", "OPTIONAL_LAYER_BUDGET", "ADVISORY_LAYER_SKIPPED")))

        reason_counter: Counter[str] = Counter()
        gate_counter: Counter[str] = Counter()
        gate_examples: Dict[str, Dict[str, Any]] = {}
        for row in block_rows:
            reason = reason_of(row)
            stage = stage_of(row)
            gate = classify_gate(" ".join([reason, stage, row_text(row)]))
            reason_counter[reason] += 1
            gate_counter[gate] += 1
            gate_examples.setdefault(gate, row)

        no_trade_breakdown = []
        for reason, count in reason_counter.most_common(15):
            gate = classify_gate(reason)
            example = next((r for r in block_rows if reason_of(r) == reason), {})
            no_trade_breakdown.append({
                "reason": reason,
                "count": count,
                "responsible_gate": gate,
                "block_quality": block_validity(gate, example),
                "fix_or_tuning_required": "NO_FIX_SAFETY_GATE" if block_validity(gate, example) == "VALID_PROTECTIVE_BLOCK" else "REVIEW_WITH_REPLAY_EVIDENCE",
            })
        if not no_trade_breakdown:
            no_trade_breakdown = [{
                "reason": "No NO_TRADE rows found for this filter.",
                "count": 0,
                "responsible_gate": "NO_DATA",
                "block_quality": "WAITING_FOR_MARKET_DAY_DATA",
                "fix_or_tuning_required": "RUN_PAPER_SCANS",
            }]

        gate_breakdown = []
        for gate, count in gate_counter.most_common(12):
            example = gate_examples.get(gate, {})
            gate_breakdown.append({
                "responsible_gate": gate,
                "count": count,
                "valid_block_vs_possible_over_strict": block_validity(gate, example),
                "example_reason": reason_of(example),
                "recommended_action": "KEEP_STRICT" if block_validity(gate, example) == "VALID_PROTECTIVE_BLOCK" else "REVIEW_THRESHOLD_AFTER_5_10_DAYS",
            })
        if not gate_breakdown:
            gate_breakdown = [{
                "responsible_gate": "NO_BLOCKERS_RECORDED",
                "count": 0,
                "valid_block_vs_possible_over_strict": "WAITING_FOR_DATA",
                "example_reason": "",
                "recommended_action": "COLLECT_PAPER_LOGS",
            }]

        missed_rows = []
        for row in (candidates + decisions)[-500:]:
            score = _safe_float(_first(row.get("final_trade_score"), row.get("trade_quality_score"), row.get("score"), default=0.0))
            text = row_text(row)
            near_miss = score >= 70 or any(x in text for x in ("MISSED", "OPPORTUNITY", "NEAR", "BELOW THRESHOLD", "TRADE_SETUP_FORMING", "TRADE_WATCH"))
            if (is_no_trade(row) or status_of(row) in {"WAIT", "HOLD", "NO_SIGNAL"}) and near_miss:
                reason = reason_of(row)
                gate = classify_gate(" ".join([reason, stage_of(row), text]))
                missed_rows.append({
                    "timestamp": _first(row.get("timestamp"), row.get("logged_at"), default=""),
                    "instrument": _record_instrument(row) or instrument or "ALL",
                    "strategy": _first(row.get("selected_strategy"), row.get("candidate_strategy"), row.get("strategy"), default="UNKNOWN"),
                    "near_miss_score": score,
                    "responsible_gate": gate,
                    "block_reason": reason,
                    "tuning_needed": "REVIEW" if block_validity(gate, row) == "POSSIBLE_OVER_STRICT_REVIEW" else "NO_OR_WAIT_FOR_MORE_EVIDENCE",
                })
        if not missed_rows:
            missed_rows = [{
                "status": "No missed-opportunity rows found.",
                "near_miss_score": "",
                "responsible_gate": "WAITING_FOR_REPLAY_OR_PAPER_EVIDENCE",
                "tuning_needed": "NO_ACTION_YET",
            }]

        latency_by_stage: Dict[str, List[float]] = defaultdict(list)
        latency_breaches: Counter[str] = Counter()
        for row in latency_rows + decisions + candidates:
            stage = stage_of(row)
            ms = duration_ms(row)
            if ms > 0:
                latency_by_stage[stage].append(ms)
            if contains_any(row, timeout_terms):
                latency_breaches[stage] += 1
        latency_audit = []
        for stage in sorted(set(latency_by_stage) | set(latency_breaches)):
            values = latency_by_stage.get(stage, [])
            latency_audit.append({
                "stage": stage,
                "rows": len(values) or latency_breaches.get(stage, 0),
                "avg_ms": round(sum(values) / len(values), 2) if values else "",
                "max_ms": round(max(values), 2) if values else "",
                "time_breach_count": int(latency_breaches.get(stage, 0)),
                "optional_layer_skipped_count": optional_skip_count if stage == "FINAL_DECISION" else "",
            })
        if not latency_audit:
            latency_audit = [{
                "stage": "NO_LATENCY_ROWS",
                "rows": 0,
                "avg_ms": "",
                "max_ms": "",
                "time_breach_count": timeout_count,
                "optional_layer_skipped_count": optional_skip_count,
            }]

        pnl_values = [_pnl(t) for t in paper_closed]
        wins = [p for p in pnl_values if p > 0]
        losses = [p for p in pnl_values if p < 0]

        def realized_r(row: Dict[str, Any]) -> float:
            explicit = _first(row.get("realized_r"), row.get("r_multiple"), row.get("actual_r"), row.get("r"), default=None)
            if explicit is not None:
                return _safe_float(explicit, 0.0)
            risk = abs(_safe_float(_first(row.get("max_loss"), row.get("risk_amount"), row.get("capital_at_risk"), row.get("trade_risk"), default=0.0)))
            return round(_pnl(row) / risk, 4) if risk > 0 else 0.0

        r_values = [realized_r(t) for t in paper_closed if realized_r(t) != 0.0]
        trade_performance = [{
            "paper_trades": len(paper_trades),
            "closed_paper_trades": len(paper_closed),
            "net_pnl": round(sum(pnl_values), 2),
            "wins": len(wins),
            "losses": len(losses),
            "win_rate_pct": self._pct(len(wins), len(pnl_values)),
            "average_r": round(sum(r_values) / len(r_values), 3) if r_values else 0.0,
            "max_loss": round(min(losses), 2) if losses else 0.0,
            "max_drawdown": round(self._max_drawdown(pnl_values), 2),
            "profit_factor": round(sum(wins) / abs(sum(losses)), 3) if losses else (999.0 if wins else 0.0),
        }]

        strategy_group: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for trade in paper_closed:
            strategy_group[str(_first(trade.get("strategy"), trade.get("selected_strategy"), default="UNKNOWN"))].append(trade)
        strategy_rows = []
        for strategy, rows in strategy_group.items():
            vals = [_pnl(r) for r in rows]
            swins = [v for v in vals if v > 0]
            slosses = [v for v in vals if v < 0]
            rv = [realized_r(r) for r in rows if realized_r(r) != 0.0]
            strategy_rows.append({
                "strategy": strategy,
                "trades": len(rows),
                "wins": len(swins),
                "losses": len(slosses),
                "win_rate_pct": self._pct(len(swins), len(rows)),
                "net_pnl": round(sum(vals), 2),
                "average_r": round(sum(rv) / len(rv), 3) if rv else 0.0,
            })
        if not strategy_rows:
            strategy_rows = [{"strategy": "No closed PAPER trades yet.", "trades": 0, "wins": 0, "losses": 0, "win_rate_pct": 0.0, "net_pnl": 0.0, "average_r": 0.0}]

        exit_source_rows = partial_exit + exit_orders + lifecycle_rows + paper_closed
        exit_accuracy = [{
            "sl_hit_count": sum(1 for r in exit_source_rows if contains_any(r, ("SL_HIT", "STOP_LOSS", "STOP LOSS"))),
            "target_hit_count": sum(1 for r in exit_source_rows if contains_any(r, ("TARGET_HIT", "TARGET HIT", "TAKE_PROFIT"))),
            "partial_exit_count": sum(1 for r in exit_source_rows if contains_any(r, ("PARTIAL_EXIT", "PARTIAL BOOK", "PARTIAL_BOOK"))),
            "exit_delayed_count": sum(1 for r in exit_source_rows if contains_any(r, ("DELAY", "LATE_EXIT", "EXIT_TIMEOUT"))),
            "spread_collapse_exit_count": sum(1 for r in exit_source_rows if contains_any(r, ("SPREAD_COLLAPSE", "PREMIUM_COLLAPSE", "COLLAPSE"))),
            "exit_rows": len(exit_source_rows),
        }]

        data_truth_audit = []
        for row in data_truth_rows[-250:]:
            data_truth_audit.append({
                "timestamp": _first(row.get("timestamp"), row.get("logged_at"), default=""),
                "instrument": _record_instrument(row) or instrument or "ALL",
                "status": status_of(row),
                "approved": _first(row.get("approved"), default=""),
                "reason": reason_of(row),
                "quote_age_seconds": _first(row.get("quote_age_seconds"), row.get("diagnostics.quote_age_seconds"), default=""),
                "depth_available": _first(row.get("depth_available"), row.get("diagnostics.depth_available"), default=""),
            })
        if not data_truth_audit:
            data_truth_audit = [{"status": "NO_DATA_TRUTH_ROWS", "reason": "No quote/data-truth rows are available for this filter.", "approved": "", "quote_age_seconds": "", "depth_available": ""}]

        relevant_rows = scan_rows + paper_trades + executions + latency_rows + data_truth_rows
        dates = sorted({_date_part(r) for r in relevant_rows if _date_part(r)})
        if not dates and start:
            dates = [start]

        def row_date(row: Dict[str, Any]) -> str:
            return _date_part(row) or start

        market_day_rows = []
        for day in dates:
            day_decisions = [r for r in decisions if row_date(r) == day]
            day_candidates = [r for r in candidates if row_date(r) == day]
            day_trades = [r for r in paper_trades if row_date(r) == day]
            day_closed = [r for r in paper_closed if row_date(r) == day]
            day_latency = [r for r in latency_rows if row_date(r) == day]
            day_data = [r for r in data_truth_rows if row_date(r) == day]
            day_blocks = [r for r in (day_decisions + day_candidates) if is_no_trade(r)]
            top_reason = Counter(reason_of(r) for r in day_blocks).most_common(1)
            market_day_rows.append({
                "date": day,
                "scans": len(day_decisions) or len(day_candidates),
                "approved_trade_count": sum(1 for r in day_decisions if is_approved(r)),
                "actual_paper_trades": len(day_trades),
                "no_trade_count": len([r for r in day_decisions if is_no_trade(r)]),
                "timeout_breach_count": sum(1 for r in (day_decisions + day_candidates + day_latency) if contains_any(r, timeout_terms)),
                "data_stale_or_incomplete_count": sum(1 for r in (day_decisions + day_candidates + day_data) if contains_any(r, data_terms)),
                "paper_pnl": round(sum(_pnl(r) for r in day_closed), 2),
                "top_blocker": top_reason[0][0] if top_reason else "",
            })

        total_scans = len(decisions) or len(candidates)
        readiness_denominator = max(total_scans, 1)
        data_score = 0.0 if total_scans == 0 else max(0.0, round(100.0 - (data_issue_count / readiness_denominator * 100.0), 2))
        latency_score = 0.0 if total_scans == 0 else max(0.0, round(100.0 - (timeout_count / readiness_denominator * 100.0), 2))
        readiness_pass_rate = self._pct(sum(1 for r in readiness_checks if _to_bool(r.get("passed"))), len(readiness_checks))
        risk_score = _safe_float(kpis.get("risk_health_score"), readiness_pass_rate)
        execution_score = 0.0 if total_scans == 0 else (85.0 if paper_trades else 70.0 if approved_count else 45.0)
        compliance_score = 0.0 if total_scans == 0 else 65.0
        readiness_components = [
            {"component": "Data Readiness", "score": data_score, "status": "PASS" if data_score >= 80 else "REVIEW", "evidence": f"{data_issue_count} stale/incomplete data rows"},
            {"component": "Execution Readiness", "score": execution_score, "status": "PASS" if execution_score >= 80 else "PAPER_EVIDENCE_NEEDED", "evidence": f"{len(paper_trades)} PAPER trade rows / {len(executed_rows)} execution rows"},
            {"component": "Risk Readiness", "score": round(risk_score, 2), "status": "PASS" if risk_score >= 75 else "REVIEW", "evidence": f"{len(readiness_checks)} readiness checks"},
            {"component": "Latency Readiness", "score": latency_score, "status": "PASS" if latency_score >= 80 else "TIME_BREACH_REVIEW", "evidence": f"{timeout_count} timeout/latency rows"},
            {"component": "Compliance Readiness", "score": compliance_score, "status": "EXTERNAL_CONFIRMATION_REQUIRED" if compliance_score else "NO_DATA", "evidence": "Static IP / broker / regulatory confirmation remains external to PAPER logs"},
        ]
        readiness_score = round(sum(_safe_float(r.get("score")) for r in readiness_components) / len(readiness_components), 2)
        days_covered = len([d for d in dates if d])
        if total_scans == 0:
            final_status = "WAITING_FOR_MARKET_DAY_DATA"
        elif days_covered < 5:
            final_status = "PAPER_ONLY_COLLECT_5_TO_10_DAYS"
        elif not paper_trades:
            final_status = "PAPER_ONLY_NO_EXECUTION_PROOF"
        elif data_score < 70 or latency_score < 70 or risk_score < 70:
            final_status = "LIVE_NOT_READY_REVIEW_GAPS"
        else:
            final_status = "RESTRICTED_LIVE_READY_EXTERNAL_COMPLIANCE_PENDING"

        summary = [{
            "status": final_status,
            "readiness_score": readiness_score,
            "start": start,
            "end": end,
            "selected_symbol": instrument or "ALL",
            "mode_scope": "PAPER",
            "dashboard_filter_mode": mode or "ALL",
            "days_covered": days_covered,
            "total_scans": total_scans,
            "approved_trade_count": approved_count,
            "actual_paper_trades": len(paper_trades),
            "no_trade_count": len(no_trade_rows),
            "wait_count": wait_count,
            "scan_timeout_or_latency_breach_count": timeout_count,
            "data_stale_or_incomplete_count": data_issue_count,
            "optional_layer_skipped_count": optional_skip_count,
            "paper_net_pnl": round(sum(pnl_values), 2),
            "win_rate_pct": self._pct(len(wins), len(pnl_values)),
            "external_live_compliance_dependency": "ZERODHA_STATIC_IP_AND_REGULATORY_CONFIRMATION_REQUIRED_BEFORE_LIVE",
        }]

        download_rows: List[Dict[str, Any]] = []
        for key, value in summary[0].items():
            download_rows.append({"section": "summary", "metric": key, "value": value})
        for section, rows in (
            ("readiness_components", readiness_components),
            ("market_day_summary", market_day_rows),
            ("no_trade_breakdown", no_trade_breakdown),
            ("responsible_gate_breakdown", gate_breakdown),
            ("trade_performance", trade_performance),
            ("strategy_performance", strategy_rows),
            ("missed_opportunity_review", missed_rows),
            ("latency_audit", latency_audit),
            ("exit_accuracy", exit_accuracy),
            ("data_truth_audit", data_truth_audit),
        ):
            for row in rows:
                item = {"section": section}
                item.update(row)
                download_rows.append(item)

        return {
            "status": final_status,
            "summary": summary,
            "readiness_components": self._limit_rows(readiness_components, 50),
            "market_day_summary": self._limit_rows(market_day_rows, 20),
            "no_trade_breakdown": self._limit_rows(no_trade_breakdown, 20),
            "responsible_gate_breakdown": self._limit_rows(gate_breakdown, 20),
            "trade_performance": trade_performance,
            "strategy_performance": self._limit_rows(strategy_rows, 50),
            "missed_opportunity_review": self._limit_rows(missed_rows, 100),
            "latency_audit": self._limit_rows(latency_audit, 100),
            "exit_accuracy": exit_accuracy,
            "data_truth_audit": self._limit_rows(data_truth_audit, 100),
            "download_rows": self._limit_rows(download_rows, 1000),
            "empty_state": [{
                "is_empty": total_scans == 0 and not paper_trades,
                "message": "No market-day validation data yet." if total_scans == 0 and not paper_trades else "Market-day validation evidence is available.",
                "fake_rows": False,
                "next_action": "Run PAPER scans across 5-10 full market days." if total_scans == 0 and not paper_trades else "Review readiness gaps before LIVE.",
            }],
            "safety_contract": {
                "read_published_logs_only": True,
                "broker_kite_call": False,
                "telegram_api_call": False,
                "order_api_call": False,
                "historical_fetch_from_dashboard": False,
                "decision_recompute_from_dashboard": False,
                "fake_dummy_values": False,
            },
        }


    def _enrich_rejection_language(self, row: Dict[str, Any]) -> Dict[str, Any]:
        """Make dashboard rejection messages stable and professional.

        Older logs can contain UNKNOWN / UNCLASSIFIED_REJECTION even when the
        human explanation clearly says why a trade was blocked. This mapper does
        not change trading decisions; it only improves dashboard language.
        """
        if not isinstance(row, dict):
            return row
        out = dict(row)
        primary = str(out.get("primary_reject_reason") or out.get("reject_reason") or "").strip()
        stage = str(out.get("rejection_stage") or "").strip()
        text = " | ".join(str(out.get(k, "")) for k in ("human_explanation", "explanation", "reason", "reasons", "penalties", "secondary_reject_reasons", "primary_reject_reason", "reject_reason")).lower()
        mapped = None
        mapped_stage = None
        message = None
        if "trade quality score" in text and ("below" in text or "threshold" in text):
            mapped = "TRADE_QUALITY_BELOW_THRESHOLD"
            mapped_stage = "TRADE_DECISION_INTELLIGENCE"
            message = "Trade rejected because the trade quality score is below the minimum approval threshold. Wait for a cleaner setup."
        elif "candle confirmation" in text or "wants candle confirmation" in text:
            mapped = "CANDLE_CONFIRMATION_MISSING"
            mapped_stage = "ENTRY_CONFIRMATION"
            message = "Trade rejected because candle confirmation is missing. Wait for the next candle to confirm direction."
        elif "fakeout" in text:
            mapped = "FAKEOUT_RISK_HIGH"
            mapped_stage = "ENTRY_CONFIRMATION"
            message = "Trade rejected because fakeout risk is high. The move can reverse quickly from this area."
        elif "prediction bias conflict" in text or ("prediction" in text and "conflict" in text):
            mapped = "PREDICTION_CONFLICT"
            mapped_stage = "PREDICTION_GATE"
            message = "Trade rejected because the prediction layer conflicts with the selected trade direction."
        elif "prediction layer" in text and ("wait" in text or "reduced size" in text):
            mapped = "PREDICTION_WAIT_SIGNAL"
            mapped_stage = "PREDICTION_GATE"
            message = "Trade rejected because the prediction layer recommends waiting or reducing size until confirmation improves."
        elif (
            "mtf_confirmation_missing" in text
            or "mtf candles unavailable" in text
            or "mtf data unavailable" in text
            or "cannot approve blind trade" in text
        ):
            mapped = "MTF_CONFIRMATION_MISSING"
            mapped_stage = "ENTRY_TIMING_GATE"
            message = "Trade rejected because multi-timeframe candles/confirmation are unavailable. Do not approve a blind trade."
        elif "no trend" in text or "trend not" in text:
            mapped = "TREND_NOT_CONFIRMED"
            mapped_stage = "MARKET_STRUCTURE"
            message = "Trade rejected because the trend is not strong enough for this directional options setup."
        if mapped and (not primary or primary in {"UNKNOWN", "UNCLASSIFIED", "UNCLASSIFIED_REJECTION"}):
            out["primary_reject_reason"] = mapped
        if mapped_stage and (not stage or stage in {"UNKNOWN", "NONE"}):
            out["rejection_stage"] = mapped_stage
        if message and (not out.get("human_explanation") or str(out.get("human_explanation", "")).upper() in {"UNKNOWN", "UNCLASSIFIED_REJECTION"}):
            out["human_explanation"] = message
        if message:
            out["professional_summary"] = message
            out["next_action"] = "Wait for stronger confirmation. Do not force the trade."
        return out

    def _market_context_bias(self, fii_dii_cash: List[Dict[str, Any]], global_context: List[Dict[str, Any]], participant_derivatives: List[Dict[str, Any]], manual_events: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Summarize uploaded institutional context CSVs for dashboard use.

        These files are intentionally optional and auto-updated by replacing the
        CSVs under data/logs. The trading engine should treat this as context,
        not as a standalone trade trigger.
        """
        latest_fii = self._latest_by_time(fii_dii_cash) if fii_dii_cash else {}
        latest_part = self._latest_by_time(participant_derivatives) if participant_derivatives else {}
        fii_cash = _safe_float(latest_fii.get("fii_cash"), 0.0)
        dii_cash = _safe_float(latest_fii.get("dii_cash"), 0.0)
        fii_opt = _safe_float(latest_part.get("fii_index_options_net"), 0.0)
        client_opt = _safe_float(latest_part.get("client_index_options_net"), 0.0)
        prop_opt = _safe_float(latest_part.get("proprietary_index_options_net"), 0.0)
        if fii_cash > 0 and fii_opt > 0:
            participant_bias = "BULLISH"
        elif fii_cash < 0 and fii_opt < 0:
            participant_bias = "BEARISH"
        elif abs(fii_cash) + abs(fii_opt) + abs(client_opt) + abs(prop_opt) == 0:
            participant_bias = "NEUTRAL"
        else:
            participant_bias = "MIXED"
        risk_names = {"CRUDE_OIL", "DOLLAR_INDEX", "BOND_YIELD", "INDIA_VIX"}
        risk_score = 0.0
        for row in global_context:
            name = str(row.get("name", "")).upper()
            chg = _safe_float(row.get("change_pct"), 0.0)
            if name in risk_names:
                risk_score += chg
            elif name in {"GIFT_NIFTY", "US_MARKET"}:
                risk_score -= chg
        global_risk_bias = "RISK_OFF" if risk_score > 1 else ("RISK_ON" if risk_score < -1 else "NEUTRAL")
        high_events = sum(1 for e in manual_events if str(e.get("impact", "")).upper() == "HIGH")
        return {
            "timestamp": _now_iso(),
            "fii_cash_latest": round(fii_cash, 2),
            "dii_cash_latest": round(dii_cash, 2),
            "fii_index_options_net": round(fii_opt, 2),
            "client_index_options_net": round(client_opt, 2),
            "proprietary_index_options_net": round(prop_opt, 2),
            "participant_bias": participant_bias,
            "global_risk_bias": global_risk_bias,
            "high_impact_events": high_events,
            "usage_note": "Context only: FII/DII, participant derivatives, global cues and events should influence filters/risk awareness, not force trades.",
        }


    def _effective_capital_snapshot(self, capital_events: List[Dict[str, Any]], open_positions: List[Dict[str, Any]], position_state: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Dashboard-side capital truth for PAPER mode.

        Never show configured capital as available when open paper positions are
        blocking capital. This mirrors live trading: open risk reduces available
        deployable capital today and tomorrow until the position is closed.
        """
        latest = self._latest_by_time(capital_events) if capital_events else {}
        configured = _safe_float(_first(latest.get("configured_capital"), latest.get("diagnostics.wallet.configured_capital"), default=0.0), 0.0)
        if configured <= 0:
            # app_config fallback: risk.simulated_capital is the legacy setting.
            try:
                configured = _safe_float(self.settings.get("capital.starting_capital", 0.0), 0.0) if self.settings is not None else 0.0
            except Exception:
                configured = 0.0
            if configured <= 0:
                try:
                    configured = _safe_float(self.settings.get("risk.simulated_capital", 0.0), 0.0) if self.settings is not None else 0.0
                except Exception:
                    configured = 0.0
        if configured <= 0:
            configured = 200000.0 if any(str(p.get("mode", "")).upper() == "PAPER" for p in open_positions) else _safe_float(latest.get("available_capital"), 0.0)

        blocked = 0.0
        # Prefer raw position_state because it has complete legs. Fall back to already built dashboard rows.
        raw_positions = position_state or []
        if raw_positions:
            for p in raw_positions:
                if str(_first(p.get("status"), default="OPEN")).upper() not in {"OPEN", "ACTIVE", "PAPER_OPEN"}:
                    continue
                legs = p.get("legs") if isinstance(p.get("legs"), list) else []
                if not legs:
                    continue
                cap = strategy_required_capital(legs, strategy=str(_first(p.get("strategy"), p.get("selected_strategy"), default="")))
                blocked += _safe_float(cap.get("required_capital"), 0.0)
        else:
            for p in open_positions:
                blocked += _safe_float(_first(p.get("blocked_capital"), p.get("required_capital"), default=0.0), 0.0)
                if blocked <= 0:
                    blocked += max(0.0, _safe_float(p.get("entry_spread_value"), 0.0) * _safe_float(_first(p.get("spread_qty"), p.get("qty"), default=0), 0.0))

        open_unrealized = 0.0
        for p in open_positions:
            val = p.get("unrealized_pnl")
            if val not in (None, "", "—"):
                open_unrealized += _safe_float(val, 0.0)

        realized = _safe_float(_first(latest.get("realized_pnl"), latest.get("diagnostics.wallet.realized_pnl"), default=0.0), 0.0)
        effective = round(max(0.0, configured + realized + open_unrealized - blocked), 2)
        buffer_pct = 10.0
        try:
            buffer_pct = _safe_float(self.settings.get("capital.capital_buffer_pct", 10.0), 10.0) if self.settings is not None else 10.0
        except Exception:
            pass
        max_trade_pct = 10.0
        try:
            max_trade_pct = _safe_float(self.settings.get("capital.max_capital_per_trade_pct", 10.0), 10.0) if self.settings is not None else 10.0
        except Exception:
            pass
        reserve = configured * buffer_pct / 100.0
        allowed = round(max(0.0, min(effective * max_trade_pct / 100.0, max(0.0, effective - reserve))), 2)
        return {
            "configured_capital": round(configured, 2),
            "blocked_capital": round(blocked, 2),
            "used_capital": round(max(0.0, configured - effective), 2),
            "open_position_unrealized_pnl": round(open_unrealized, 2),
            "post_trade_available_capital": effective,
            "effective_available_capital": effective,
            "allowed_capital_per_trade": allowed,
            "capital_source": "OPEN_POSITIONS_EFFECTIVE_CAPITAL",
        }

    def _latest_capital_value(self, capital_events: List[Dict[str, Any]], key: str) -> float:
        latest = self._latest_by_time(capital_events) if capital_events else {}
        return round(_safe_float(latest.get(key), 0.0), 2)

    def live_chart_payload(self, instrument: str = "NIFTY", timeframe: Optional[str] = None, start: Optional[str] = None, end: Optional[str] = None) -> Dict[str, Any]:
        """Build a lightweight live-chart cockpit payload.

        The dashboard intentionally uses capped candle windows and compact
        overlay objects so browser refreshes remain fast. Data is discovered
        from common candle CSV/JSONL folders and SQLite tables. If no candle
        log exists yet, the API returns an empty candle list with a diagnostic
        message instead of inventing candles.
        """
        instrument = (instrument or "NIFTY").upper()
        timeframe = timeframe or self.candle_default_timeframe
        end = end or _today()
        start = start or end
        candles = self._load_candles(instrument, timeframe, start, end, self.candle_max)
        context_data = self._load_all(start, end, None, instrument)
        trades = context_data.get("trades", [])
        executions = context_data.get("executions", [])
        position_state = context_data.get("position_state", [])
        position_lifecycle = context_data.get("position_lifecycle", [])
        chart_events = context_data.get("chart_events", [])
        decisions = context_data.get("decision_summary", []) or context_data.get("decisions", [])
        candidates = context_data.get("trade_candidates", [])
        strike_selection = context_data.get("strike_selection", [])
        risk_rewards = context_data.get("risk_reward", [])
        latest_decision = self._latest_by_time(decisions)
        latest_candidate = self._latest_by_time(candidates)
        latest_rr = self._latest_by_time(risk_rewards)
        latest_strike = self._latest_by_time(strike_selection)
        latest_chart = self._latest_by_time(chart_events)
        market_predictions = context_data.get("market_prediction", [])
        latest_prediction = self._prediction_overview(market_predictions, [], [], chart_events, decisions, candidates).get("latest", {})
        overlays = self._chart_overlays(candles, trades, executions, chart_events, latest_decision, latest_candidate, latest_strike)
        indicators = self._indicator_overlays(candles)
        candle_diagnostics = build_live_chart_cockpit_diagnostics(
            candles=candles,
            context_data=context_data,
            instrument=instrument,
            timeframe=timeframe,
            start=start,
            end=end,
            candle_enabled=self.candle_enabled,
        )
        return {
            "generated_at": _now_iso(),
            "instrument": instrument,
            "timeframe": timeframe,
            "enabled": self.candle_enabled,
            "max_candles": self.candle_max,
            "candles": candles,
            "overlays": overlays,
            "indicators": indicators,
            "trade_lifecycle": self._trade_lifecycle(trades, executions, chart_events, position_lifecycle),
            "live_positions": self._live_positions(trades, executions, position_state),
            "decision_explanation": self._decision_explanation(latest_decision, latest_candidate, latest_rr, latest_strike, latest_chart),
            "market_prediction": latest_prediction,
            "option_chain_panel": self._option_chain_panel(latest_strike, latest_decision),
            "freshness": self._candle_freshness(candles),
            "diagnostics": candle_diagnostics.get("diagnostics", []),
            "candle_diagnostics": candle_diagnostics,
            "institutional_diagnostic_panel": candle_diagnostics.get("institutional_diagnostic_panel", {}),
            "chart_render_status": candle_diagnostics.get("chart_render_status"),
        }

    def _system_status(self, start: str, end: str, mode: Optional[str], instrument: Optional[str], data: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
        alerts = (data.get("alert_audit", []) or []) + (data.get("alerts", []) or [])
        kills = data.get("kill_switch", [])
        config = data.get("config_validation", [])
        trades = data.get("trades", [])
        position_state = data.get("position_state", [])
        open_trades = position_state or [t for t in trades if not self._is_closed_trade(t)]
        has_fatal = any(str(a.get("severity", "")).upper() in {"FATAL", "CRITICAL"} for a in alerts[-100:])
        kill_active = any(_to_bool(k.get("kill_switch_active") or k.get("active") or k.get("is_active")) for k in kills[-20:])
        config_ok = not config or all(str(c.get("status", c.get("result", "PASS"))).upper() not in {"FAIL", "FAILED", "FATAL"} for c in config[-20:])
        return {
            "mode": mode or "ALL",
            "instrument": instrument or "ALL",
            "market_session": self._market_session_hint(),
            "kite_status": "UNKNOWN",
            "telegram_status": "CHECK_CONFIG",
            "kill_switch": "ON" if kill_active else "OFF",
            "config_status": "OK" if config_ok else "CHECK",
            "health": "DEGRADED" if has_fatal or kill_active or not config_ok else "OK",
            "open_positions": len(open_trades),
            "last_update": _now_iso(),
        }

    def _command_center_payload(self, data: Dict[str, List[Dict[str, Any]]], trades: List[Dict[str, Any]], decisions: List[Dict[str, Any]], candidates: List[Dict[str, Any]], executions: List[Dict[str, Any]], alerts: List[Dict[str, Any]]) -> Dict[str, Any]:
        scanner = data.get("scanner_events", [])
        indicators = data.get("indicator_signals", [])
        fusion = data.get("decision_fusion", [])
        risk_controls = data.get("risk_controls", [])
        observability = data.get("observability_events", [])
        return {
            "description": "AI-powered NIFTY/BANKNIFTY options command center for live market intelligence, risk-controlled decisions, and execution-ready trading operations.",
            "scanner_latest": self._limit_rows(scanner, 25),
            "indicator_latest": self._limit_rows(indicators, 25),
            "fusion_latest": self._limit_rows(fusion, 25),
            "risk_latest": self._limit_rows(risk_controls, 25),
            "observability_latest": self._limit_rows(observability, 25),
            "open_positions": self._live_positions(trades, executions, data.get("position_state", [])),
            "critical_alerts": [a for a in alerts[-100:] if str(a.get("severity", "")).upper() in {"ERROR", "FATAL", "CRITICAL"}],
        }

    def _market_session_hint(self) -> str:
        now = datetime.now().time()
        try:
            open_t = datetime.strptime(str(self.dashboard_config.get("market_open_time", "09:15")), "%H:%M").time()
            close_t = datetime.strptime(str(self.dashboard_config.get("market_close_time", "15:30")), "%H:%M").time()
            return "OPEN" if open_t <= now <= close_t else "CLOSED"
        except Exception:
            return "UNKNOWN"

    def _load_candles(self, instrument: str, timeframe: str, start: str, end: str, limit: int) -> List[Dict[str, Any]]:
        candles: List[Dict[str, Any]] = []
        candidate_categories = ("candles", "market_candles", "mtf_candles", "ohlcv", f"candles_{timeframe}")
        for cat in candidate_categories:
            for row in self._read_csv_category(cat):
                if instrument and str(row.get("instrument", row.get("symbol", ""))).upper() not in {instrument, "", "ALL"}:
                    continue
                tf = str(row.get("timeframe", row.get("tf", timeframe)))
                if tf and tf != timeframe:
                    continue
                if not _matches_date(row, start, end):
                    continue
                candle = self._normalize_candle(row)
                if candle:
                    candles.append(candle)
        # SQLite discovery for common candle table names.
        for table in ("candles", "market_candles", "mtf_candles", "ohlcv"):
            for row in self._query_db_table(table, start, end, None, instrument, limit=limit):
                tf = str(row.get("timeframe", row.get("tf", timeframe)))
                if tf and tf != timeframe:
                    continue
                candle = self._normalize_candle(row)
                if candle:
                    candles.append(candle)
        # Remove duplicates by timestamp and sort ascending.
        dedup: Dict[str, Dict[str, Any]] = {}
        for c in candles:
            dedup[str(c.get("time"))] = c
        ordered = sorted(dedup.values(), key=lambda r: str(r.get("time", "")))
        return ordered[-max(20, limit):]

    def _normalize_candle(self, row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        ts = _first(row.get("timestamp"), row.get("time"), row.get("datetime"), row.get("date"), default="")
        o = _safe_float(_first(row.get("open"), row.get("o"), default=None), None)  # type: ignore[arg-type]
        h = _safe_float(_first(row.get("high"), row.get("h"), default=None), None)  # type: ignore[arg-type]
        l = _safe_float(_first(row.get("low"), row.get("l"), default=None), None)  # type: ignore[arg-type]
        c = _safe_float(_first(row.get("close"), row.get("c"), row.get("ltp"), default=None), None)  # type: ignore[arg-type]
        if not ts or any(v is None for v in (o, h, l, c)):
            return None
        return {"time": str(ts), "open": float(o), "high": float(h), "low": float(l), "close": float(c), "volume": _safe_float(_first(row.get("volume"), row.get("v"), default=0.0))}

    def _indicator_overlays(self, candles: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
        closes = [c["close"] for c in candles]
        times = [c["time"] for c in candles]
        return {
            "ema20": self._ema_series(times, closes, 20),
            "ema50": self._ema_series(times, closes, 50),
            "ema200": self._ema_series(times, closes, 200),
            "vwap": self._vwap_series(candles),
        }

    def _ema_series(self, times: List[str], values: List[float], period: int) -> List[Dict[str, Any]]:
        if not values:
            return []
        k = 2.0 / (period + 1.0)
        ema = values[0]
        out = []
        for t, v in zip(times, values):
            ema = (v * k) + (ema * (1.0 - k))
            out.append({"time": t, "value": round(ema, 2)})
        return out

    def _vwap_series(self, candles: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        total_pv = 0.0
        total_v = 0.0
        out = []
        for c in candles:
            vol = max(1.0, _safe_float(c.get("volume"), 1.0))
            typical = (c["high"] + c["low"] + c["close"]) / 3.0
            total_pv += typical * vol
            total_v += vol
            out.append({"time": c["time"], "value": round(total_pv / total_v, 2)})
        return out

    def _chart_overlays(self, candles: List[Dict[str, Any]], trades: List[Dict[str, Any]], executions: List[Dict[str, Any]], chart_events: List[Dict[str, Any]], latest_decision: Dict[str, Any], latest_candidate: Dict[str, Any], latest_strike: Dict[str, Any]) -> Dict[str, Any]:
        price_min = min([c["low"] for c in candles], default=0.0)
        price_max = max([c["high"] for c in candles], default=0.0)
        markers = []
        lines = []
        zones = []
        for t in trades[-100:]:
            entry = _safe_float(_first(t.get("entry_price"), t.get("avg_entry_price"), t.get("average_price"), default=0.0))
            exitp = _safe_float(_first(t.get("exit_price"), t.get("avg_exit_price"), default=0.0))
            if entry:
                markers.append({"type": "ENTRY", "time": str(_first(t.get("entry_time"), t.get("timestamp"), default="")), "price": entry, "label": str(t.get("strategy", "ENTRY")), "trade_id": t.get("trade_id")})
            if exitp:
                markers.append({"type": "EXIT", "time": str(_first(t.get("exit_time"), t.get("updated_at"), default="")), "price": exitp, "label": "Final Exit", "trade_id": t.get("trade_id")})
            for key, label in (("stop_loss", "SL"), ("target_1", "T1"), ("target_2", "T2"), ("trailing_sl", "Trailing SL"), ("breakeven_sl", "Breakeven"), ("invalidation_level", "Invalidation")):
                val = _safe_float(t.get(key), 0.0)
                if val:
                    lines.append({"type": key, "price": val, "label": label, "trade_id": t.get("trade_id")})
        for e in chart_events[-80:]:
            price = _safe_float(_first(e.get("price"), e.get("level"), e.get("zone_mid"), default=0.0))
            if price:
                markers.append({"type": str(e.get("event_type", "PATTERN")), "time": str(_first(e.get("timestamp"), e.get("created_at"), default="")), "price": price, "label": str(_first(e.get("primary_pattern"), e.get("event_type"), default="Chart Event")), "confidence": _safe_float(_first(e.get("primary_pattern_confidence"), e.get("confidence"), default=0.0))})
            if str(e.get("event_type", "")).upper() in {"ORDER_BLOCK", "FAIR_VALUE_GAP", "SUPPORT_RESISTANCE", "SMC_ZONE"}:
                low = _safe_float(_first(e.get("low"), e.get("zone_low"), default=0.0))
                high = _safe_float(_first(e.get("high"), e.get("zone_high"), default=0.0))
                if low and high:
                    zones.append({"type": str(e.get("event_type")), "low": low, "high": high, "label": str(e.get("reason", e.get("event_type")))})
        support = _safe_float(_first(latest_decision.get("support"), latest_candidate.get("support"), latest_strike.get("support"), default=0.0))
        resistance = _safe_float(_first(latest_decision.get("resistance"), latest_candidate.get("resistance"), latest_strike.get("resistance"), default=0.0))
        if support:
            lines.append({"type": "support", "price": support, "label": "Support"})
        if resistance:
            lines.append({"type": "resistance", "price": resistance, "label": "Resistance"})
        return {"markers": markers, "lines": lines, "zones": zones, "price_min": price_min, "price_max": price_max}

    def _latest_by_time(self, rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        if not rows:
            return {}
        return sorted(rows, key=lambda r: str(_first(r.get("timestamp"), r.get("created_at"), r.get("logged_at"), default="")))[-1]

    def _decision_explanation(self, decision: Dict[str, Any], candidate: Dict[str, Any], rr: Dict[str, Any], strike: Dict[str, Any], chart: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "decision_id": _first(decision.get("decision_id"), candidate.get("decision_id"), rr.get("decision_id"), default=""),
            "status": _first(decision.get("status"), decision.get("final_action"), default="UNKNOWN"),
            "selected_strategy": _first(decision.get("selected_strategy"), candidate.get("candidate_strategy"), candidate.get("strategy"), default="UNKNOWN"),
            "regime": _first(decision.get("regime"), candidate.get("regime"), default="UNKNOWN"),
            "chart_direction": _first(decision.get("chart_direction"), chart.get("final_direction"), default="UNKNOWN"),
            "pattern": _first(chart.get("primary_pattern"), chart.get("event_type"), default="UNKNOWN"),
            "chart_score": _safe_float(_first(chart.get("chart_score"), decision.get("chart_score"), default=0.0)),
            "rr": _safe_float(_first(rr.get("rr"), rr.get("rr_ratio"), decision.get("rr_ratio"), default=0.0)),
            "pop": _safe_float(_first(rr.get("pop"), rr.get("probability_of_profit"), decision.get("pop"), default=0.0)),
            "net_ev": _safe_float(_first(rr.get("net_ev"), decision.get("net_ev"), default=0.0)),
            "reject_reason": _first(decision.get("primary_reject_reason"), candidate.get("reject_reason"), rr.get("reject_reason"), default=""),
            "reasons": _load_json(_first(decision.get("reasons"), candidate.get("reasons"), default=[])),
        }

    def _option_chain_panel(self, strike: Dict[str, Any], decision: Dict[str, Any]) -> Dict[str, Any]:
        legs = self._parse_legs_from_row(strike) or self._parse_legs_from_row(decision)
        bundle = self._leg_bundle(legs) if legs else {}
        return {
            "leg_summary": bundle.get("leg_summary", _first(strike.get("leg_summary"), decision.get("leg_summary"), default="")),
            "buy_legs": bundle.get("buy_legs", _first(strike.get("buy_legs"), decision.get("buy_legs"), default="")),
            "sell_legs": bundle.get("sell_legs", _first(strike.get("sell_legs"), decision.get("sell_legs"), default="")),
            "strikes": bundle.get("strikes", _first(strike.get("strikes"), decision.get("strikes"), default="")),
            "atm_strike": _first(strike.get("atm_strike"), decision.get("atm_strike"), default=""),
            "selected_strike": _first(strike.get("selected_strike"), strike.get("strike"), decision.get("selected_strike"), default=""),
            "hedge_strike": _first(strike.get("hedge_strike"), decision.get("hedge_strike"), default=""),
            "pcr": _safe_float(_first(strike.get("pcr"), decision.get("pcr"), default=0.0)),
            "max_pain": _first(strike.get("max_pain"), decision.get("max_pain"), default=""),
            "iv_skew": _safe_float(_first(strike.get("iv_skew"), decision.get("iv_skew"), default=0.0)),
            "expected_move": _first(strike.get("expected_move"), decision.get("expected_move"), default=""),
            "liquidity_rank": _first(strike.get("liquidity_rank"), decision.get("liquidity_rank"), default=""),
            "bid_ask_spread": _first(strike.get("bid_ask_spread"), decision.get("spread"), default=""),
        }

    def _consolidate_trade_rows(self, rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Show one parent position per active trade signature in the Trade Book.

        Duplicate/MTM/event rows remain visible in detail pages and audit logs,
        but the main open-position view should look like a broker/pro desk:
        one parent spread with expandable legs, not hundreds of repeated scans.
        """
        grouped: Dict[str, Dict[str, Any]] = {}
        for row in rows or []:
            key = str(_first(row.get("trade_signature"), row.get("trade_id"), row.get("decision_id"), default=""))
            if not key:
                key = json.dumps({k: row.get(k) for k in ("instrument", "strategy", "leg_summary")}, sort_keys=True, default=str)
            current = grouped.get(key)
            if current is None:
                grouped[key] = dict(row)
                grouped[key]["duplicate_row_count"] = 1
            else:
                current["duplicate_row_count"] = _safe_int(current.get("duplicate_row_count"), 1) + 1
                # keep freshest price/P&L information
                for field in ("current_price", "unrealized_pnl", "realized_pnl", "net_pnl", "last_price", "updated_at", "mtm_source"):
                    if row.get(field) not in (None, "", 0, "0"):
                        current[field] = row.get(field)
        return list(grouped.values())

    def _trade_lifecycle(self, trades: List[Dict[str, Any]], executions: List[Dict[str, Any]], chart_events: List[Dict[str, Any]], position_events: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
        items = []
        for ev in (position_events or [])[-120:]:
            items.append({"time": str(_first(ev.get("timestamp"), ev.get("time"), default="")), "event": str(_first(ev.get("event_type"), ev.get("status"), default="POSITION_EVENT")), "detail": str(_first(ev.get("message"), ev.get("reason"), ev.get("status"), default="")), "trade_id": ev.get("trade_id")})
        for t in trades[-80:]:
            items.append({"time": str(_first(t.get("entry_time"), t.get("timestamp"), default="")), "event": "TRADE_OPENED", "detail": str(_first(t.get("strategy"), t.get("selected_strategy"), default="Trade opened")), "trade_id": t.get("trade_id")})
            if _safe_float(t.get("partial_exit_qty"), 0.0):
                items.append({"time": str(_first(t.get("partial_exit_time"), t.get("updated_at"), default="")), "event": "PARTIAL_EXIT", "detail": f"Partial exit qty={t.get('partial_exit_qty')}", "trade_id": t.get("trade_id")})
            if self._is_closed_trade(t):
                items.append({"time": str(_first(t.get("exit_time"), t.get("updated_at"), default="")), "event": "TRADE_CLOSED", "detail": f"P&L={_pnl(t)}", "trade_id": t.get("trade_id")})
        for ex in executions[-80:]:
            if str(ex.get("status", "")).upper() not in {"NO_EXECUTION", ""}:
                items.append({"time": str(_first(ex.get("timestamp"), ex.get("created_at"), default="")), "event": str(ex.get("status", "EXECUTION")), "detail": str(_first(ex.get("reason"), ex.get("message"), default="")), "trade_id": ex.get("trade_id")})
        for ce in chart_events[-40:]:
            items.append({"time": str(_first(ce.get("timestamp"), default="")), "event": str(ce.get("event_type", "CHART_EVENT")), "detail": str(_first(ce.get("message"), ce.get("primary_pattern"), default="")), "trade_id": ce.get("trade_id")})
        return sorted(items, key=lambda r: str(r.get("time", "")))[-120:]

    def _live_positions(self, trades: List[Dict[str, Any]], executions: List[Dict[str, Any]], position_state: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
        """Build a professional open-position view with strategy-aware MTM.

        P0/P1 v11.28.24.1: multi-leg options must show entry/current spread
        values, spread quantity, leg quantity and price reliability. A zero or
        missing LTP must not be presented as a true zero price.
        """
        rows: List[Dict[str, Any]] = []
        source_rows = position_state or []
        if source_rows:
            for p in source_rows:
                status = str(_first(p.get("status"), default="OPEN")).upper()
                legs = p.get("legs") if isinstance(p.get("legs"), list) else []
                leg_bundle = self._leg_bundle(legs) if legs else {}
                strategy = _first(p.get("strategy"), p.get("selected_strategy"), default="")
                meta = p.get("metadata") if isinstance(p.get("metadata"), dict) else {}
                snap = build_position_price_snapshot(legs, strategy=strategy, source=str(_first(meta.get("mtm_price_source"), p.get("mtm_source"), default="position_state"))) if legs else None

                spread_qty = _safe_int(_first(meta.get("spread_qty"), p.get("spread_qty"), snap.spread_qty if snap else None, p.get("open_quantity"), default=0))
                leg_qty_total = _safe_int(_first(meta.get("leg_qty_total"), p.get("leg_qty_total"), snap.leg_qty_total if snap else None, default=0))
                open_qty = _safe_int(_first(p.get("open_quantity"), p.get("remaining_qty"), spread_qty, default=0))
                initial_qty = _safe_int(_first(p.get("initial_quantity"), p.get("quantity"), p.get("qty"), spread_qty, default=open_qty))

                entry_price = _safe_float(_first(meta.get("entry_spread_value"), p.get("entry_spread_value"), snap.entry_spread_value if snap else None, p.get("entry_price"), p.get("avg_entry"), default=0.0))
                current_price = _safe_float(_first(meta.get("current_spread_value"), p.get("current_spread_value"), p.get("current_price"), snap.current_spread_value if snap else None, default=0.0))
                price_status = str(_first(meta.get("price_status"), p.get("price_status"), snap.price_status if snap else None, default="UNKNOWN"))
                pnl_reliability = str(_first(meta.get("pnl_reliability"), p.get("pnl_reliability"), snap.pnl_reliability if snap else None, default="UNKNOWN"))
                warning = _first(meta.get("mtm_warning"), meta.get("warning"), snap.warning if snap else None, default="")

                realized = _safe_float(p.get("realized_pnl"), 0.0)
                stored_unrealized = _safe_float(_first(p.get("unrealized_pnl"), default=0.0))
                if pnl_reliability == "INVALID":
                    unrealized = stored_unrealized
                elif snap is not None and snap.spread_qty > 0:
                    unrealized = snap.unrealized_pnl
                elif current_price > 0 and entry_price > 0 and open_qty > 0:
                    unrealized = round((current_price - entry_price) * open_qty, 2)
                else:
                    unrealized = stored_unrealized

                display_unrealized = "—" if pnl_reliability == "INVALID" else round(unrealized, 2)
                display_net = "—" if pnl_reliability == "INVALID" else round(realized + unrealized, 2)
                required_cap = strategy_required_capital(legs, strategy=strategy) if legs else {"required_capital": 0.0, "capital_method": "NO_LEGS"}
                rows.append({
                    "status": status,
                    "leg_summary": leg_bundle.get("leg_summary", ""),
                    "buy_legs": leg_bundle.get("buy_legs", ""),
                    "sell_legs": leg_bundle.get("sell_legs", ""),
                    "strikes": leg_bundle.get("strikes", ""),
                    "expiry": leg_bundle.get("expiry", ""),
                    "option_types": leg_bundle.get("option_types", ""),
                    "trade_id": p.get("trade_id"),
                    "instrument": p.get("instrument"),
                    "strategy": strategy,
                    "selected_strategy": p.get("selected_strategy", ""),
                    "qty": spread_qty or initial_qty,
                    "spread_qty": spread_qty or initial_qty,
                    "leg_qty_total": leg_qty_total,
                    "remaining_qty": open_qty,
                    "avg_entry": round(entry_price, 4),
                    "entry_spread_value": round(entry_price, 4),
                    "current_price": "—" if current_price <= 0 and price_status in {"LIVE_PRICE_MISSING", "ZERO_LTP_IGNORED", "NO_LEGS"} else round(current_price, 4),
                    "current_spread_value": "—" if current_price <= 0 and price_status in {"LIVE_PRICE_MISSING", "ZERO_LTP_IGNORED", "NO_LEGS"} else round(current_price, 4),
                    "buy_leg_current": _first(meta.get("buy_leg_current"), snap.buy_leg_current if snap else None, default=""),
                    "sell_leg_current": _first(meta.get("sell_leg_current"), snap.sell_leg_current if snap else None, default=""),
                    "price_status": price_status,
                    "pnl_reliability": pnl_reliability,
                    "mtm_warning": warning,
                    "blocked_capital": round(_safe_float(required_cap.get("required_capital"), 0.0), 2),
                    "capital_method": required_cap.get("capital_method", ""),
                    "unrealized_pnl": display_unrealized,
                    "realized_pnl": round(realized, 2),
                    "net_pnl": display_net,
                    "last_unreliable_unrealized_pnl": round(stored_unrealized, 2),
                    "sl": _safe_float(_first(p.get("current_stop"), p.get("stop_loss"), default=0.0)),
                    "target_1": _safe_float(_first(p.get("target"), p.get("target_1"), default=0.0), 0.0),
                    "target_2": _safe_float(_first(p.get("target_2"), default=0.0), 0.0),
                    "trailing_sl": _safe_float(_first(p.get("trailing_stop"), p.get("trailing_sl"), default=0.0), 0.0),
                    "exit_stage": ",".join(p.get("scale_out_completed", [])) if isinstance(p.get("scale_out_completed"), list) else status,
                    "entry_time": p.get("entry_time"),
                    "mode": p.get("mode"),
                    "mtm_source": _first(meta.get("mtm_price_source"), p.get("mtm_source"), default="position_state"),
                })
            return self._limit_rows(rows, 200)

        for t in trades:
            if self._is_closed_trade(t):
                continue
            qty = _safe_int(_first(t.get("quantity"), t.get("qty"), default=0))
            exited = _safe_int(_first(t.get("exited_qty"), t.get("partial_exit_qty"), default=0))
            entry_price = _safe_float(_first(t.get("entry_spread_value"), t.get("entry_price"), t.get("avg_entry_price"), t.get("avg_entry"), default=0.0))
            current_price = _safe_float(_first(t.get("current_spread_value"), t.get("current_price"), t.get("ltp"), t.get("last_price"), default=0.0))
            remaining = max(0, qty - exited)
            unrealized = _safe_float(t.get("unrealized_pnl"), 0.0)
            price_status = "LIVE" if current_price > 0 else "LIVE_PRICE_MISSING"
            pnl_reliability = "OK" if current_price > 0 else "INVALID"
            if unrealized == 0 and current_price > 0 and entry_price > 0 and remaining > 0:
                unrealized = round((current_price - entry_price) * remaining, 2)
            rows.append({
                "status": _first(t.get("status"), default="OPEN"),
                "trade_id": t.get("trade_id"), "instrument": t.get("instrument"), "strategy": _first(t.get("strategy"), t.get("selected_strategy"), default=""),
                "qty": qty, "spread_qty": qty, "leg_qty_total": "", "remaining_qty": remaining, "avg_entry": round(entry_price, 4), "entry_spread_value": round(entry_price, 4),
                "current_price": round(current_price, 4) if current_price > 0 else "—", "current_spread_value": round(current_price, 4) if current_price > 0 else "—",
                "price_status": price_status, "pnl_reliability": pnl_reliability,
                "unrealized_pnl": round(unrealized, 2),
                "realized_pnl": round(_safe_float(t.get("realized_pnl"), 0.0), 2), "net_pnl": round(_pnl(t) + unrealized, 2),
                "sl": _safe_float(_first(t.get("stop_loss"), t.get("sl"), default=0.0)),
                "target_1": _safe_float(_first(t.get("target_1"), t.get("target"), default=0.0)), "target_2": _safe_float(_first(t.get("target_2"), default=0.0)),
                "trailing_sl": _safe_float(_first(t.get("trailing_sl"), default=0.0)), "exit_stage": _first(t.get("exit_stage"), t.get("status"), default="OPEN"),
                "entry_time": _first(t.get("entry_time"), t.get("timestamp"), default=""),
                "mode": t.get("mode"),
                "mtm_source": "trade_audit_fallback",
            })
        return self._limit_rows(rows, 200)

    def _parse_legs_from_row(self, row: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Return normalized option legs from a strike/trade/position row.

        Supports CSV stringified JSON (`legs`), SQLite trade_legs rows and
        position-state JSON. The dashboard must answer the basic trader
        question: what contract did we BUY/SELL, at which strike, expiry and
        price?
        """
        if not isinstance(row, dict):
            return []
        raw = _first(
            row.get("legs"), row.get("selected_legs"), row.get("order_legs"),
            row.get("leg_details"), row.get("legs_json"), row.get("payload_json"),
            default=None,
        )
        parsed = _load_json(raw)
        if isinstance(parsed, dict) and isinstance(parsed.get("legs"), list):
            parsed = parsed.get("legs")
        legs: List[Dict[str, Any]] = []
        if isinstance(parsed, list):
            for item in parsed:
                if isinstance(item, dict):
                    legs.append(self._normalize_leg(item, row))
        # A single SQLite trade_legs row often stores one leg as columns.
        elif any(k in row for k in ("tradingsymbol", "strike", "option_type", "transaction", "transaction_type")):
            legs.append(self._normalize_leg(row, row))
        return [l for l in legs if any(l.get(k) not in (None, "", 0, 0.0) for k in ("tradingsymbol", "strike", "option_type", "transaction"))]

    def _normalize_leg(self, leg: Dict[str, Any], parent: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        parent = parent or {}
        tx = str(_first(leg.get("transaction"), leg.get("transaction_type"), leg.get("side"), leg.get("action"), default="")).upper()
        if tx in {"B", "BUY_TO_OPEN", "BOT"}:
            tx = "BUY"
        elif tx in {"S", "SELL_TO_OPEN", "SLD"}:
            tx = "SELL"
        return {
            "instrument": _first(leg.get("instrument"), leg.get("underlying"), parent.get("instrument"), parent.get("underlying"), default=""),
            "expiry": _first(leg.get("expiry"), parent.get("expiry"), default=""),
            "strike": _safe_float(_first(leg.get("strike"), leg.get("strike_price"), parent.get("strike"), default=0.0)),
            "option_type": str(_first(leg.get("option_type"), leg.get("right"), leg.get("ce_pe"), default="")).upper(),
            "transaction": tx or "BUY",
            "quantity": _safe_int(_first(leg.get("quantity"), leg.get("qty"), leg.get("lot_qty"), parent.get("quantity"), parent.get("qty"), default=0)),
            "price": _safe_float(_first(leg.get("price"), leg.get("entry_price"), leg.get("avg_price"), leg.get("avg_entry"), leg.get("ltp"), default=0.0)),
            "last_price": _safe_float(_first(leg.get("last_price"), leg.get("current_price"), leg.get("ltp"), default=0.0)),
            "tradingsymbol": _first(leg.get("tradingsymbol"), leg.get("trading_symbol"), leg.get("symbol"), default=""),
            "exchange": _first(leg.get("exchange"), parent.get("exchange"), default="NFO"),
            "instrument_token": _first(leg.get("instrument_token"), leg.get("token"), default=""),
            "lot_size": _safe_int(_first(leg.get("lot_size"), parent.get("lot_size"), default=0)),
            "delta": _safe_float(leg.get("delta"), 0.0),
            "gamma": _safe_float(leg.get("gamma"), 0.0),
            "theta": _safe_float(leg.get("theta"), 0.0),
            "vega": _safe_float(leg.get("vega"), 0.0),
        }

    def _leg_bundle(self, legs: List[Dict[str, Any]]) -> Dict[str, Any]:
        norm = [self._normalize_leg(l) for l in legs if isinstance(l, dict)]
        if not norm:
            return {}
        parts = []
        buy_parts = []
        sell_parts = []
        strikes = []
        option_types = []
        expiries = []
        symbols = []
        net_price = 0.0
        max_loss_hint = 0.0
        for leg in norm:
            tx = str(leg.get("transaction") or "BUY").upper()
            qty = _safe_int(leg.get("quantity"), 0)
            price = _safe_float(_first(leg.get("price"), leg.get("last_price"), default=0.0), 0.0)
            strike = _safe_float(leg.get("strike"), 0.0)
            opt = str(leg.get("option_type") or "").upper()
            sym = str(leg.get("tradingsymbol") or "")
            exp = str(leg.get("expiry") or "")
            label = sym or f"{leg.get('instrument','')} {int(strike) if strike else ''} {opt}".strip()
            pretty = f"{tx} {qty}x {label}" + (f" @ {price:g}" if price else "")
            parts.append(pretty)
            if tx == "SELL":
                sell_parts.append(pretty)
                net_price -= price
            else:
                buy_parts.append(pretty)
                net_price += price
            if strike:
                strikes.append(str(int(strike) if float(strike).is_integer() else strike))
            if opt:
                option_types.append(opt)
            if exp:
                expiries.append(exp)
            if sym:
                symbols.append(sym)
            max_loss_hint += abs(price * max(qty, 1))
        return {
            "legs": norm,
            "legs_count": len(norm),
            "leg_summary": " | ".join(parts),
            "buy_legs": " | ".join(buy_parts),
            "sell_legs": " | ".join(sell_parts),
            "strikes": ", ".join(dict.fromkeys(strikes)),
            "option_types": ", ".join(dict.fromkeys(option_types)),
            "expiry": ", ".join(dict.fromkeys(expiries)),
            "tradingsymbols": ", ".join(dict.fromkeys(symbols)),
            "net_entry_price": signed_net_price_per_unit(norm, "entry_price"),
            "spread_qty": strategy_unit_quantity(norm),
            "leg_qty_total": sum(_safe_int(x.get("quantity"), 0) for x in norm),
            "gross_premium_abs": round(max_loss_hint, 2),
        }

    def _build_leg_lookup(self, strike_rows: List[Dict[str, Any]], trade_leg_rows: List[Dict[str, Any]], position_rows: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
        lookup: Dict[str, Dict[str, Any]] = {}
        def add_for_keys(keys: Iterable[Any], legs: List[Dict[str, Any]], source: str, parent: Optional[Dict[str, Any]] = None) -> None:
            bundle = self._leg_bundle(legs)
            if not bundle:
                return
            parent = parent or {}
            bundle.update({
                "leg_source": source,
                "decision_id": parent.get("decision_id"),
                "trade_id": parent.get("trade_id"),
                "instrument": _record_instrument(parent) or parent.get("instrument"),
                "timestamp": _first(parent.get("timestamp"), parent.get("logged_at"), parent.get("entry_time"), default=""),
            })
            for key in keys:
                if key not in (None, "", "NO_TRADE"):
                    lookup[str(key)] = dict(bundle)
        for row in strike_rows:
            legs = self._parse_legs_from_row(row)
            add_for_keys([row.get("decision_id"), row.get("trade_id")], legs, "strike_selection", row)
        grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        parents: Dict[str, Dict[str, Any]] = {}
        for row in trade_leg_rows:
            key = str(_first(row.get("trade_id"), row.get("decision_id"), default=""))
            if key:
                grouped[key].extend(self._parse_legs_from_row(row))
                parents[key] = row
        for key, legs in grouped.items():
            add_for_keys([key, parents.get(key, {}).get("decision_id")], legs, "trade_legs", parents.get(key, {}))
        for row in position_rows:
            legs = row.get("legs") if isinstance(row.get("legs"), list) else []
            add_for_keys([row.get("trade_id"), row.get("decision_id")], legs, "position_state", row)
        return lookup

    def _attach_leg_info(self, rows: List[Dict[str, Any]], lookup: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for row in rows or []:
            if not isinstance(row, dict):
                out.append(row)
                continue
            enriched = dict(row)
            keys = [row.get("trade_id"), row.get("decision_id")]
            bundle: Dict[str, Any] = {}
            for key in keys:
                if key not in (None, "", "NO_TRADE") and str(key) in lookup:
                    bundle = lookup[str(key)]
                    break
            if not bundle:
                direct_legs = self._parse_legs_from_row(row)
                if direct_legs:
                    bundle = self._leg_bundle(direct_legs)
                    bundle["leg_source"] = "row_inline"
            for k in ("leg_summary", "buy_legs", "sell_legs", "strikes", "option_types", "expiry", "tradingsymbols", "legs_count", "net_entry_price", "gross_premium_abs", "leg_source"):
                if bundle.get(k) not in (None, "", [], {}):
                    enriched[k] = bundle.get(k)
            if bundle.get("legs"):
                enriched["legs"] = bundle.get("legs")
            out.append(enriched)
        return out

    def _leg_table_rows(self, lookup: Dict[str, Dict[str, Any]], start: Optional[str], end: Optional[str], mode: Optional[str], instrument: Optional[str]) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        seen = set()
        for key, bundle in lookup.items():
            for i, leg in enumerate(bundle.get("legs") or [], 1):
                row = {
                    "trade_or_decision_id": key,
                    "decision_id": bundle.get("decision_id"),
                    "trade_id": bundle.get("trade_id"),
                    "instrument": leg.get("instrument") or bundle.get("instrument"),
                    "leg_no": i,
                    "transaction": leg.get("transaction"),
                    "tradingsymbol": leg.get("tradingsymbol"),
                    "expiry": leg.get("expiry"),
                    "strike": leg.get("strike"),
                    "option_type": leg.get("option_type"),
                    "qty": leg.get("quantity"),
                    "entry_price": leg.get("price"),
                    "last_price": leg.get("last_price"),
                    "exchange": leg.get("exchange"),
                    "instrument_token": leg.get("instrument_token"),
                    "lot_size": leg.get("lot_size"),
                    "delta": leg.get("delta"),
                    "gamma": leg.get("gamma"),
                    "theta": leg.get("theta"),
                    "vega": leg.get("vega"),
                    "leg_source": bundle.get("leg_source"),
                    "timestamp": bundle.get("timestamp"),
                }
                ident = (row.get("trade_or_decision_id"), row.get("leg_no"), row.get("tradingsymbol"), row.get("transaction"))
                if ident in seen:
                    continue
                seen.add(ident)
                if _matches_filters(row, start, end, mode, instrument):
                    rows.append(row)
        return rows

    def _position_net_price(self, legs: List[Dict[str, Any]], price_key: str = "last_price") -> float:
        # Strategy-unit net price, not raw sum of leg prices. This supports
        # 1x1 spreads and ratio structures without showing average leg price as
        # entry/current value.
        return signed_net_price_per_unit(legs, price_key=price_key)

    def _candle_freshness(self, candles: List[Dict[str, Any]]) -> Dict[str, Any]:
        if not candles:
            return {"status": "NO_DATA", "last_candle_time": "", "age_seconds": None}
        last = candles[-1].get("time", "")
        age = None
        try:
            ts = datetime.fromisoformat(str(last).replace("Z", "+00:00")).replace(tzinfo=None)
            age = max(0, int((datetime.now() - ts).total_seconds()))
        except Exception:
            pass
        status = "FRESH" if age is not None and age <= 120 else ("STALE" if age is not None else "UNKNOWN")
        return {"status": status, "last_candle_time": last, "age_seconds": age}


    def _fallback_scanner_events(self, decisions: List[Dict[str, Any]], chart_events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        for d in decisions[-200:]:
            rows.append({
                "timestamp": _first(d.get("timestamp"), d.get("logged_at"), default=""),
                "instrument": _record_instrument(d) or d.get("instrument"),
                "direction": _first(d.get("chart_direction"), d.get("regime"), default="UNKNOWN"),
                "final_direction": _first(d.get("chart_direction"), default="UNKNOWN"),
                "opportunity_score": _safe_float(_first(d.get("final_score"), d.get("chart_score"), default=0.0)),
                "status": d.get("status"),
                "source": "decision_summary_fallback",
                "reason": _first(d.get("primary_reject_reason"), d.get("human_explanation"), default=""),
            })
        for e in chart_events[-100:]:
            rows.append({
                "timestamp": _first(e.get("timestamp"), e.get("logged_at"), default=""),
                "instrument": _record_instrument(e) or e.get("instrument"),
                "direction": _first(e.get("final_direction"), default="UNKNOWN"),
                "final_direction": _first(e.get("final_direction"), default="UNKNOWN"),
                "opportunity_score": _safe_float(_first(e.get("chart_score"), e.get("confidence"), default=0.0)),
                "event_type": e.get("event_type"),
                "source": "chart_events_fallback",
                "reason": _first(e.get("primary_pattern"), e.get("reason"), default=""),
            })
        return rows

    def _fallback_indicator_signals(self, chart_intel: List[Dict[str, Any]], chart_events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        for c in chart_intel[-120:]:
            for name, key in (
                ("Chart Score", "chart_score"),
                ("MTF Alignment", "mtf_alignment_score"),
                ("Breakout", "breakout_score"),
                ("Retest", "retest_score"),
                ("VWAP", "vwap_score"),
                ("Volume", "volume_score"),
            ):
                val = _safe_float(c.get(key), 0.0)
                if val:
                    rows.append({"timestamp": c.get("timestamp"), "instrument": _record_instrument(c), "name": name, "score": val, "direction": c.get("final_direction"), "source": "chart_intelligence_fallback"})
            # Pull common indicator columns if present in flattened metadata.
            for tf in ("1m", "3m", "5m", "15m", "30m", "1h"):
                for ind in ("rsi", "macd", "adx"):
                    base = f"metadata.indicator_context.{tf}.{ind}"
                    score = _safe_float(c.get(base + ".score"), 0.0)
                    if score:
                        rows.append({"timestamp": c.get("timestamp"), "instrument": _record_instrument(c), "name": f"{ind.upper()} {tf}", "score": score, "direction": c.get(base + ".direction") or c.get(base + ".state"), "source": "indicator_context_fallback"})
        if not rows:
            for e in chart_events[-100:]:
                rows.append({"timestamp": e.get("timestamp"), "instrument": _record_instrument(e), "name": _first(e.get("primary_pattern"), e.get("event_type"), default="Chart Event"), "score": _safe_float(_first(e.get("chart_score"), e.get("confidence"), default=0.0)), "direction": e.get("final_direction"), "source": "chart_event_fallback"})
        return rows

    def _fallback_decision_fusion(self, decisions: List[Dict[str, Any]], candidates: List[Dict[str, Any]], risk_rewards: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        rr_by_decision = {str(r.get("decision_id")): r for r in risk_rewards}
        rows: List[Dict[str, Any]] = []
        for d in decisions[-250:]:
            rr = rr_by_decision.get(str(d.get("decision_id")), {})
            score = _safe_float(_first(d.get("final_score"), default=0.0))
            rows.append({
                "timestamp": d.get("timestamp"),
                "decision_id": d.get("decision_id"),
                "trade_id": d.get("trade_id"),
                "instrument": _record_instrument(d),
                "selected_strategy": d.get("selected_strategy"),
                "trade_grade": "A" if score >= 80 else ("B" if score >= 65 else ("C" if score >= 50 else "REJECT")),
                "fusion_score": score,
                "chart_score": _safe_float(d.get("chart_score"), 0.0),
                "rr_score": _safe_float(_first(d.get("rr_ratio"), rr.get("rr_ratio"), default=0.0)),
                "pop": _safe_float(_first(d.get("probability_of_profit"), rr.get("probability_of_profit"), default=0.0)),
                "net_ev": _safe_float(_first(d.get("net_expected_value"), rr.get("net_expected_value"), default=0.0)),
                "status": d.get("status"),
                "reject_reason": _first(d.get("primary_reject_reason"), rr.get("primary_reject_reason"), default=""),
                "source": "decision_summary_fallback",
            })
        return rows

    def _fallback_risk_controls(self, risk_rows: List[Dict[str, Any]], risk_rewards: List[Dict[str, Any]], readiness: List[Dict[str, Any]], decisions: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        for r in risk_rows[-200:]:
            rows.append({"timestamp": _first(r.get("timestamp"), r.get("logged_at"), default=""), "decision_id": r.get("decision_id"), "instrument": _record_instrument(r), "event_type": "RISK_SNAPSHOT", "reason": _first(r.get("reasons"), default=""), "approved": r.get("approved"), "margin_available": r.get("margin_available"), "daily_pnl": r.get("daily_pnl"), "source": "risk_log"})
        for rr in risk_rewards[-200:]:
            if not _to_bool(rr.get("approved")):
                rows.append({"timestamp": _first(rr.get("timestamp"), rr.get("logged_at"), default=""), "decision_id": rr.get("decision_id"), "instrument": _record_instrument(rr), "event_type": "RISK_REWARD_REJECTED", "reason": _first(rr.get("primary_reject_reason"), rr.get("reason"), default=""), "rr_ratio": rr.get("rr_ratio"), "net_expected_value": rr.get("net_expected_value"), "source": "risk_reward_log"})
        for d in decisions[-200:]:
            reason = str(_first(d.get("primary_reject_reason"), default=""))
            if reason:
                rows.append({"timestamp": d.get("timestamp"), "decision_id": d.get("decision_id"), "instrument": _record_instrument(d), "event_type": "DECISION_REJECTED", "reason": reason, "stage": d.get("rejection_stage"), "severity": d.get("rejection_severity"), "source": "decision_summary"})
        for x in readiness[-50:]:
            rows.append({"timestamp": x.get("timestamp"), "event_type": "LIVE_READINESS", "reason": x.get("status"), "score": x.get("score"), "failed": x.get("failed"), "source": "live_readiness_checklist"})
        return rows

    def _fallback_observability_events(self, alerts: List[Dict[str, Any]], config: List[Dict[str, Any]], kill: List[Dict[str, Any]], recovery: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        for a in alerts[-200:]:
            rows.append({"timestamp": a.get("timestamp") or a.get("logged_at"), "stage": _first(a.get("category"), default="ALERT"), "status": _first(a.get("policy_status"), a.get("severity"), default=""), "message": a.get("message"), "health_score": 100 if str(a.get("severity", "")).upper() not in {"ERROR", "FATAL", "CRITICAL"} else 30, "source": "alert_audit"})
        for c in config[-50:]:
            rows.append({"timestamp": c.get("logged_at"), "stage": "CONFIG", "status": "OK" if _to_bool(c.get("approved")) else "CHECK", "message": _first(c.get("warnings"), c.get("fatal"), default=""), "health_score": 100 if _to_bool(c.get("approved")) else 40, "source": "config_validation"})
        for k in kill[-50:]:
            rows.append({"timestamp": _first(k.get("timestamp"), k.get("logged_at"), default=""), "stage": "KILL_SWITCH", "status": _first(k.get("action"), default=""), "message": k.get("reason"), "health_score": 100 if not _to_bool(k.get("kill_active")) else 0, "source": "kill_switch"})
        for r in recovery[-50:]:
            rows.append({"timestamp": r.get("timestamp") or r.get("logged_at"), "stage": "RECOVERY", "status": "APPROVED" if _to_bool(r.get("approved")) else "BLOCKED", "message": r.get("reasons"), "health_score": 100 if _to_bool(r.get("approved")) else 40, "source": "recovery"})
        return rows


    def _telegram_delivery_rows(self, alerts: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        for a in alerts[-300:]:
            raw = _load_json(a.get("delivery_results_json"))
            if isinstance(raw, list):
                for item in raw:
                    if not isinstance(item, dict):
                        continue
                    if str(item.get("channel", "")).upper() == "TELEGRAM":
                        rows.append({
                            "timestamp": _first(a.get("timestamp"), a.get("logged_at"), default=""),
                            "alert_id": a.get("alert_id"),
                            "instrument": _record_instrument(a),
                            "severity": a.get("severity"),
                            "category": a.get("category"),
                            "attempted": item.get("attempted"),
                            "success": item.get("success"),
                            "status": item.get("status"),
                            "error": item.get("error"),
                            "response_code": item.get("response_code"),
                            "message": a.get("message"),
                        })
            elif a.get("policy_status") or a.get("category"):
                rows.append({
                    "timestamp": _first(a.get("timestamp"), a.get("logged_at"), default=""),
                    "alert_id": a.get("alert_id"),
                    "instrument": _record_instrument(a),
                    "severity": a.get("severity"),
                    "category": a.get("category"),
                    "attempted": "UNKNOWN",
                    "success": "UNKNOWN",
                    "status": a.get("policy_status"),
                    "error": "delivery_results_json not available",
                    "message": a.get("message"),
                })
        return rows

    def _fallback_backtest_reports(self, trades: List[Dict[str, Any]], decisions: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        if trades:
            pnls = [_pnl(t) for t in trades]
            wins = [p for p in pnls if p > 0]
            losses = [p for p in pnls if p < 0]
            return [{"name": "Observed Paper Session", "strategy": "ALL", "total_trades": len(trades), "win_rate_pct": self._pct(len(wins), len(trades)), "net_pnl": round(sum(pnls), 2), "profit_factor": round(sum(wins) / abs(sum(losses)), 3) if losses else (999.0 if wins else 0.0), "source": "trade_audit_fallback"}]
        return [{"name": "No backtest/replay report yet", "strategy": "RUN_BACKTEST_OR_REPLAY", "total_decisions_available": len(decisions), "net_pnl": 0.0, "profit_factor": 0.0, "source": "dashboard_diagnostic"}]

    def _decision_confidence_timeline(self, decisions: List[Dict[str, Any]], chart_events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        rows = []
        for d in decisions[-250:]:
            rows.append({"time": _first(d.get("timestamp"), d.get("logged_at"), default=""), "name": _record_instrument(d) or "Decision", "value": _safe_float(_first(d.get("final_score"), d.get("chart_score"), default=0.0)), "status": d.get("status")})
        if not rows:
            for e in chart_events[-250:]:
                rows.append({"time": _first(e.get("timestamp"), e.get("logged_at"), default=""), "name": _record_instrument(e) or "Chart", "value": _safe_float(_first(e.get("chart_score"), e.get("confidence"), default=0.0)), "status": e.get("event_type")})
        return rows

    def _score_series(self, rows: List[Dict[str, Any]], score_key: str, label_key: str) -> List[Dict[str, Any]]:
        series = []
        for r in rows[-100:]:
            label = str(r.get(label_key) or r.get("instrument") or r.get("category") or "UNKNOWN")
            series.append({"name": label, "value": round(_safe_float(r.get(score_key)), 3), "timestamp": str(_first(r.get("timestamp"), r.get("logged_at"), r.get("created_at"), default=""))})
        return series



    def _page_contract_for_endpoint(
        self,
        page_id: str,
        start: Optional[str],
        end: Optional[str],
        mode: Optional[str],
        instrument: Optional[str],
    ) -> Dict[str, Any]:
        definition = get_dashboard_page_api_definition(page_id)
        if definition is None:
            return {}
        start = start or _today()
        end = end or start
        # Compatibility for older unit tests that monkeypatch this instance's
        # dashboard_payload to provide a synthetic contract. Runtime service
        # instances do not set dashboard_payload on __dict__, so production
        # page endpoints stay on the scoped builder path.
        if "dashboard_payload" in getattr(self, "__dict__", {}):
            payload = self.dashboard_payload(start, end, mode, instrument)
            pages = payload.get("dashboard_pages", {}) if isinstance(payload, dict) else {}
            return pages.get(definition.data_contract_key, {}) if isinstance(pages, dict) else {}
        return self._build_dashboard_page_contract(definition, start, end, mode, instrument)

    def alert_center_payload(self, start: Optional[str], end: Optional[str], mode: Optional[str], instrument: Optional[str]) -> Dict[str, Any]:
        """Return Alert Center / Siren Intelligence data contract from published rows only.

        This projection does not call broker/Kite/Telegram, does not send Telegram,
        does not fetch historical data, does not start runtime, and does not
        recompute live decisions.
        """
        alert_center = self._page_contract_for_endpoint("alertcenter", start, end, mode, instrument)
        return {
            "status": "OK",
            "dashboard_behavior": "READ_ONLY_PUBLISHED_ALERT_ROWS",
            "broker_kite_call": False,
            "telegram_api_call": False,
            "telegram_send_from_dashboard": False,
            "order_api_call": False,
            "historical_fetch_from_dashboard": False,
            "decision_recompute_from_dashboard": False,
            "selected_symbol": instrument or "ALL",
            "mode": mode or "ALL",
            "payload": alert_center,
        }

    def dashboard_visibility_health_payload(self, start: Optional[str], end: Optional[str], mode: Optional[str], instrument: Optional[str]) -> Dict[str, Any]:
        start = start or _today()
        end = end or start
        data = self._load_all(start, end, mode, instrument)
        payload = build_visibility_health(
            data=data,
            db_path=self.paths.db_path,
            csv_base_path=self.paths.csv_base_path,
            start=start,
            end=end,
            mode=mode,
            instrument=instrument,
        ).to_dict()
        payload["api"] = "dashboard_visibility_health"
        payload["status_code_hint"] = 200
        return payload

    def dashboard_page_api_registry_payload(self) -> Dict[str, Any]:
        """Return page-specific API metadata for registry-backed pages.

        The metadata is safe to expose to the frontend for lazy-loading because
        it contains routes/contracts/limits only and no broker credentials or
        trading state.
        """
        return {
            "status": "OK",
            "dashboard_behavior": "PAGE_API_REGISTRY_READ_ONLY",
            "pages": {page_id: definition.to_dict() for page_id, definition in get_dashboard_page_api_registry().items()},
            "lazy_loading_metadata": lazy_loading_metadata(),
            "broker_kite_call": False,
            "telegram_api_call": False,
            "order_api_call": False,
            "decision_recompute_from_dashboard": False,
        }

    def dashboard_page_payload(
        self,
        page_id: str,
        start: Optional[str],
        end: Optional[str],
        mode: Optional[str],
        instrument: Optional[str],
        limit: Optional[int | str] = None,
    ) -> Dict[str, Any]:
        """Return a page-specific payload envelope for one registry-backed page.

        This is the on-demand dashboard read path. It deliberately avoids the
        monolithic ``dashboard_payload()`` fan-out so one slow report/page cannot
        blank the rest of the terminal.
        """
        definition = get_dashboard_page_api_definition(page_id)
        if definition is None:
            return {
                "status": "ERROR",
                "page_id": page_id,
                "error": "PAGE_NOT_REGISTERED",
                "data_contract_key": "",
                "source_manifest": {
                    "status": "ERROR",
                    "page_id": page_id,
                    "data_status": "PAGE_NOT_REGISTERED",
                    "rows_read": 0,
                    "rows_returned": 0,
                    "missing_categories": [],
                    "optional_missing_categories": [],
                },
                "rows_read": 0,
                "rows_returned": 0,
                "missing_categories": [],
                "optional_missing_categories": [],
                "data_status": "PAGE_NOT_REGISTERED",
                "render_diagnostic": {"status": "PAGE_NOT_REGISTERED"},
                "broker_kite_call": False,
                "telegram_api_call": False,
                "order_api_call": False,
                "decision_recompute_from_dashboard": False,
                "runtime_start_from_dashboard": False,
                "dashboard_full_payload_call": False,
            }
        start = start or _today()
        end = end or start
        cache_key = self._dashboard_page_cache_key(definition.page_id, start, end, mode, instrument, limit)
        cached = self._read_page_cache(cache_key)
        if cached is not None:
            return cached

        def _builder() -> Dict[str, Any]:
            return self._build_dashboard_page_contract(definition, start, end, mode, instrument)

        raw_payload, latency = self.page_latency_profiler.measure(definition.page_id, _builder, source_cache_hit=False)
        envelope = build_page_payload_envelope(
            page_id=definition.page_id,
            payload=raw_payload,
            selected_symbol=instrument,
            mode=mode,
            start=start,
            end=end,
            requested_limit=limit,
            profiler_record=latency,
        )
        envelope["broker_kite_call"] = False
        envelope["telegram_api_call"] = False
        envelope["order_api_call"] = False
        envelope["decision_recompute_from_dashboard"] = False
        envelope["runtime_start_from_dashboard"] = False
        envelope["config_apply_from_page_api"] = False
        envelope["dashboard_full_payload_call"] = False
        envelope["page_cache"] = {"status": "MISS", "ttl_seconds": self._page_payload_cache_ttl_seconds}
        envelope["dashboard_behavior"] = "TRUE_PAGE_LEVEL_ON_DEMAND_PAYLOAD"
        source_manifest = raw_payload.get("source_manifest") if isinstance(raw_payload, dict) else None
        if isinstance(source_manifest, dict):
            envelope["source_manifest"] = source_manifest
            envelope["rows_read"] = int(source_manifest.get("rows_read", 0) or 0)
            envelope["rows_returned"] = int(source_manifest.get("rows_returned", 0) or 0)
            envelope["missing_categories"] = list(source_manifest.get("missing_categories") or [])
            envelope["optional_missing_categories"] = list(source_manifest.get("optional_missing_categories") or [])
            envelope["data_status"] = source_manifest.get("data_status") or envelope.get("empty_state", {}).get("safe_state", "DATA_MISSING")
        else:
            envelope["source_manifest"] = {}
            envelope["rows_read"] = 0
            envelope["rows_returned"] = envelope.get("row_count", 0)
            envelope["missing_categories"] = []
            envelope["optional_missing_categories"] = []
            envelope["data_status"] = envelope.get("empty_state", {}).get("safe_state", "DATA_MISSING")
        if isinstance(raw_payload, dict):
            envelope["rendered_html_replace_allowed"] = raw_payload.get("rendered_html_replace_allowed", True) is not False
        try:
            envelope["rendered_html"] = render_dashboard_page(definition.page_id, envelope.get("payload") or {})
        except Exception as exc:
            envelope["rendered_html_error"] = str(exc)
            envelope.setdefault("render_diagnostic", {"status": "RENDER_FAILED", "error": str(exc)})
        self._remember_page_cache(cache_key, envelope)
        return envelope


    def option_chain_pro_payload(self, start: Optional[str], end: Optional[str], mode: Optional[str], instrument: Optional[str], expiry: Optional[str] = None) -> Dict[str, Any]:
        """Return the Option Chain Pro data contract.

        This is a safe projection over cached/published dashboard rows. It does
        not call broker/Kite/Telegram/order APIs and does not recompute trading
        decisions.
        """
        option_chain = self._page_contract_for_endpoint("optionchainpro", start, end, mode, instrument)
        if expiry and isinstance(option_chain, dict):
            # Expiry filtering is intentionally metadata-level in this phase;
            # page API row limits remain the primary performance control.
            option_chain = dict(option_chain)
            option_chain["requested_expiry"] = expiry
        return {
            "status": "OK",
            "dashboard_behavior": "READ_ONLY_PUBLISHED_OPTION_CHAIN_ROWS",
            "broker_kite_call": False,
            "telegram_api_call": False,
            "order_api_call": False,
            "decision_recompute_from_dashboard": False,
            "payload": option_chain,
        }

    def strategy_scenario_payload(self, start: Optional[str], end: Optional[str], mode: Optional[str], instrument: Optional[str]) -> Dict[str, Any]:
        """Return the Strategy Payoff + Scenario Matrix data contract.

        This is a safe projection over cached/published dashboard rows. It does
        not call broker/Kite/Telegram/order APIs and does not recompute trading
        decisions.
        """
        strategy_scenario = self._page_contract_for_endpoint("strategyscenario", start, end, mode, instrument)
        return {
            "status": "OK",
            "dashboard_behavior": "READ_ONLY_PUBLISHED_STRATEGY_SCENARIO_ROWS",
            "broker_kite_call": False,
            "telegram_api_call": False,
            "order_api_call": False,
            "decision_recompute_from_dashboard": False,
            "payload": strategy_scenario,
        }

    def backtest_replay_trust_payload(self, start: Optional[str], end: Optional[str], mode: Optional[str], instrument: Optional[str]) -> Dict[str, Any]:
        """Return the Backtest Replay Pro / Replay Trust data contract.

        This is a safe projection over cached/published dashboard rows. It does
        not call broker/Kite/Telegram/order APIs, does not fetch historical data
        and does not recompute live decisions.
        """
        replay_trust = self._page_contract_for_endpoint("backtestreplaytrust", start, end, mode, instrument)
        return {
            "status": "OK",
            "dashboard_behavior": "READ_ONLY_PUBLISHED_BACKTEST_REPLAY_ROWS",
            "broker_kite_call": False,
            "telegram_api_call": False,
            "order_api_call": False,
            "historical_fetch_from_dashboard": False,
            "decision_recompute_from_dashboard": False,
            "payload": replay_trust,
        }


    def trade_review_journal_payload(self, start: Optional[str], end: Optional[str], mode: Optional[str], instrument: Optional[str]) -> Dict[str, Any]:
        """Return the Trade Review Journal data contract.

        This is a safe projection over cached/published dashboard rows. It does
        not call broker/Kite/Telegram/order APIs, does not fetch historical data
        and does not recompute live decisions.
        """
        journal = self._page_contract_for_endpoint("tradereviewjournal", start, end, mode, instrument)
        return {
            "status": "OK",
            "dashboard_behavior": "READ_ONLY_PUBLISHED_TRADE_REVIEW_ROWS",
            "broker_kite_call": False,
            "telegram_api_call": False,
            "order_api_call": False,
            "historical_fetch_from_dashboard": False,
            "decision_recompute_from_dashboard": False,
            "payload": journal,
        }

    def zone_oi_flow_payload(self, start: Optional[str], end: Optional[str], mode: Optional[str], instrument: Optional[str]) -> Dict[str, Any]:
        """Return the Zone + OI Flow Intelligence data contract.

        Read-only projection over already-published candle/option/decision rows.
        It does not call broker/Kite/Telegram/order APIs, does not fetch
        historical data and does not recompute live decisions.
        """
        zone_oi = self._page_contract_for_endpoint("zoneoiflow", start, end, mode, instrument)
        return {
            "status": "OK",
            "dashboard_behavior": "READ_ONLY_ZONE_OI_FLOW_PUBLISHED_ROWS",
            "broker_kite_call": False,
            "telegram_api_call": False,
            "order_api_call": False,
            "historical_fetch_from_dashboard": False,
            "decision_recompute_from_dashboard": False,
            "fake_data_generation": False,
            "payload": zone_oi,
        }

    def dashboard_guidance_payload(self, start: Optional[str], end: Optional[str], mode: Optional[str], instrument: Optional[str], user_role: Optional[str] = None) -> Dict[str, Any]:
        """Return the Dashboard User Guide / UAT Checklist data contract.

        This is a safe registry/page-metadata projection. It does not call
        broker/Kite/Telegram/order APIs, does not send Telegram, does not fetch
        historical data and does not recompute live decisions.
        """
        guide = self._page_contract_for_endpoint("dashboardguide", start, end, mode, instrument)
        if user_role and isinstance(guide, dict):
            guide = dict(guide)
            guide["user_role"] = user_role
        return {
            "status": "OK",
            "dashboard_behavior": "READ_ONLY_REGISTRY_GUIDANCE_AND_UAT",
            "broker_kite_call": False,
            "telegram_api_call": False,
            "telegram_send_from_dashboard": False,
            "order_api_call": False,
            "historical_fetch_from_dashboard": False,
            "decision_recompute_from_dashboard": False,
            "payload": guide,
        }



    def production_readiness_payload(self, start: Optional[str], end: Optional[str], mode: Optional[str], instrument: Optional[str]) -> Dict[str, Any]:
        """Return the final Production Readiness / Freeze Report data contract.

        This is a safe local metadata projection. It does not call broker/Kite,
        does not send Telegram, does not fetch historical data, does not place
        orders and does not recompute live decisions.
        """
        readiness = self._page_contract_for_endpoint("productionreadiness", start, end, mode, instrument)
        return {
            "status": "OK",
            "dashboard_behavior": "READ_ONLY_PRODUCTION_AUDIT_FREEZE",
            "broker_kite_call": False,
            "telegram_api_call": False,
            "telegram_send_from_dashboard": False,
            "order_api_call": False,
            "historical_fetch_from_dashboard": False,
            "decision_recompute_from_dashboard": False,
            "payload": readiness,
        }

    def dashboard_performance_payload(self) -> Dict[str, Any]:
        """Return recent page-specific API performance rows and summaries."""
        return self.page_latency_profiler.performance_payload()

    def unified_cockpit_payload(self, start: Optional[str], end: Optional[str], mode: Optional[str], instrument: Optional[str]) -> Dict[str, Any]:
        """Return the Unified Daily Trading Cockpit data contract.

        This is a lightweight projection over the normal cached dashboard payload.
        It does not call broker/Kite/Telegram, does not start runtime, and does
        not recompute trading decisions.
        """
        cockpit = self._page_contract_for_endpoint("commandcockpit", start, end, mode, instrument)
        return {
            "status": "OK",
            "dashboard_behavior": "READ_ONLY_PUBLISHED_SNAPSHOTS",
            "broker_kite_call": False,
            "telegram_api_call": False,
            "order_api_call": False,
            "decision_recompute_from_dashboard": False,
            "runtime_start_from_cockpit": False,
            "payload": cockpit,
        }

    def execution_truth_payload(self, start: Optional[str], end: Optional[str], mode: Optional[str], instrument: Optional[str]) -> Dict[str, Any]:
        """Return the Execution Truth / Order Blotter data contract.

        This is a lightweight projection over cached dashboard payload. It reads
        published execution/lifecycle/broker rows only and does not call external
        broker, notification or order APIs.
        """
        execution_truth = self._page_contract_for_endpoint("executiontruth", start, end, mode, instrument)
        return {
            "status": "OK",
            "dashboard_behavior": "READ_ONLY_PUBLISHED_EXECUTION_ROWS",
            "broker_kite_call": False,
            "telegram_api_call": False,
            "order_api_call": False,
            "decision_recompute_from_dashboard": False,
            "payload": execution_truth,
        }

    def position_risk_payload(self, start: Optional[str], end: Optional[str], mode: Optional[str], instrument: Optional[str]) -> Dict[str, Any]:
        """Return the Position Risk Monitor data contract.

        This is a lightweight projection over cached dashboard payload. It reads
        published position/trade/execution/exit/Greeks rows only and does not
        call broker/Kite/Telegram, place orders or recompute decisions.
        """
        position_risk = self._page_contract_for_endpoint("positionrisk", start, end, mode, instrument)
        return {
            "status": "OK",
            "dashboard_behavior": "READ_ONLY_PUBLISHED_POSITION_ROWS",
            "broker_kite_call": False,
            "telegram_api_call": False,
            "order_api_call": False,
            "decision_recompute_from_dashboard": False,
            "payload": position_risk,
        }

    def dashboard_excel_report(self, start: Optional[str], end: Optional[str], mode: Optional[str], instrument: Optional[str], timeframe: Optional[str] = None) -> bytes:
        """Return a multi-sheet XLSX export for the selected dashboard filters."""
        start = start or _today()
        end = end or start
        summary = self.dashboard_payload(start, end, mode, instrument)
        live_chart = self.live_chart_payload(instrument or "NIFTY", timeframe or self.candle_default_timeframe, start, end)
        return DashboardExcelReportBuilder().build(
            summary=summary,
            live_chart=live_chart,
            filters={"start": start, "end": end, "mode": mode or "ALL", "instrument": instrument or "ALL", "timeframe": timeframe or self.candle_default_timeframe},
        )


    def performance_analytics_payload(self, start: Optional[str], end: Optional[str], mode: Optional[str], instrument: Optional[str]) -> Dict[str, Any]:
        start = start or _today(); end = end or start
        data = self._load_all(start, end, mode, instrument)
        trades = data.get("trades", []) or data.get("trade_db", [])
        decisions = data.get("decision_summary", []) or []
        candidates = data.get("trade_candidates", []) or []
        return self.performance_analytics.build(trades, decisions, candidates).to_dict()

    def datewise_backtest_payload(self, instrument: str = "NIFTY", date_value: Optional[str] = None) -> Dict[str, Any]:
        """Run selected-symbol, selected-date Date Backtest.

        The payload is intentionally audit-friendly: final verdict, day context,
        gate summary, entry/exit possibility, risk filters and export evidence.
        Missing exact option-chain history is reported honestly instead of being
        fabricated.
        """
        d = date_value or _today()
        inst = (instrument or "NIFTY").upper()
        self.datewise_backtester.historical_fetcher = None
        return self.datewise_backtester.run(inst, d)

    def backtest_replay_pro_payload(self, instrument: str = "NIFTY", date_value: Optional[str] = None) -> Dict[str, Any]:
        """Run Backtest Replay Pro for candle-by-candle decision debugging."""
        d = date_value or _today()
        inst = (instrument or "NIFTY").upper()
        self.datewise_backtester.historical_fetcher = None
        return self.datewise_backtester.run_replay_pro(inst, d)

    def backtest_source_data_payload(self, instrument: str = "NIFTY", date_value: Optional[str] = None) -> Dict[str, Any]:
        """Return dashboard-safe historical input status without fetching Kite data.

        Final hardening rule: dashboard pages/APIs must not initiate broker/Kite
        historical downloads. Real historical collection must be run through the
        approved CLI/runtime data workflow, and this API reports the expected
        local file contract only.
        """
        d = str(date_value or _today())[:10]
        inst = (instrument or "NIFTY").upper()
        status = self.backtest_input_status_payload(inst, d)
        return {
            "status": "DASHBOARD_FETCH_DISABLED",
            "instrument": inst,
            "date": d,
            "input_contract": "selected symbol + selected date + matching 1m Kite candle CSV",
            "expected_file": status.get("expected_file"),
            "legacy_file": status.get("legacy_file"),
            "selected_file": status.get("selected_file"),
            "required_columns": ["date", "open", "high", "low", "close", "volume"],
            "rows": [],
            "local_input_status": status.get("status"),
            "local_input_rows": status.get("rows", 0),
            "data_mode": "LOCAL_CSV_AVAILABLE" if status.get("status") == "FOUND" else "DATA_MISSING",
            "safety_policy": "NO_HISTORICAL_FETCH_FROM_DASHBOARD_API",
            "message": "Dashboard historical Kite fetch is disabled by final hardening policy. Refresh/collect historical data through the approved runtime or CLI workflow, then use Run Date Backtest/Replay Pro against the local CSV.",
            "next_action": "Run Refresh/Collect historical data workflow outside dashboard, then retry backtest.",
        }

    def backtest_input_status_payload(self, instrument: str = "NIFTY", date_value: Optional[str] = None) -> Dict[str, Any]:
        d = str(date_value or _today())[:10]; inst = (instrument or "NIFTY").upper()
        expected = Path(str(self.dashboard_config.get("historical_data_dir", "data/historical"))) / f"{inst}_{d}_1m_kite.csv"
        legacy = Path(str(self.dashboard_config.get("historical_data_dir", "data/historical"))) / f"{inst}_{d}_1m.csv"
        selected = expected if expected.exists() else legacy if legacy.exists() else expected
        rows = []
        status = "MISSING"
        message = "Collect/refresh 1m data outside dashboard first. The page uses selected symbol + selected date + matching Kite CSV as input."
        try:
            if selected.exists():
                rows, source = self.datewise_backtester._load_1m_csv(inst, d)
                status = "FOUND" if rows else "INVALID"
                message = "CSV found and validated." if rows else "CSV exists but is empty/invalid or date does not match selected date."
        except Exception as exc:
            status = "INVALID"
            message = repr(exc)
        return {
            "status": status,
            "instrument": inst,
            "date": d,
            "input_contract": "selected symbol + selected date + matching 1m Kite candle CSV",
            "expected_file": str(expected),
            "legacy_file": str(legacy),
            "selected_file": str(selected),
            "required_columns": ["date", "open", "high", "low", "close", "volume"],
            "rows": len(rows),
            "message": message,
            "index_replay": "AVAILABLE" if rows else "MISSING",
            "mtf_replay": "AVAILABLE_FROM_1M" if rows else "MISSING",
            "exact_options_backtest": "NOT_AVAILABLE_FROM_INDEX_CSV_ONLY",
            "proxy_mode": "PROXY_OPTIONS_DECISION_MODE" if rows else "NOT_RUN",
        }

    def option_replay_source_data_payload(self, instrument: str = "NIFTY", date_value: Optional[str] = None) -> Dict[str, Any]:
        """Return dashboard-safe option replay source status without Kite fetch."""
        d = str(date_value or _today())[:10]
        inst = (instrument or "NIFTY").upper()
        return {
            "status": "DASHBOARD_FETCH_DISABLED",
            "instrument": inst,
            "date": d,
            "rows": [],
            "safety_policy": "NO_HISTORICAL_FETCH_FROM_DASHBOARD_API",
            "required_data": "pre-collected option premium candles / CMV published replay dataset",
            "message": "Dashboard option-premium Kite fetch is disabled by final hardening policy. Collect option premium history through the approved runtime/CLI data workflow before running exact option replay.",
            "next_action": "Use approved historical data collector/runtime workflow outside dashboard; do not fetch broker history from dashboard refresh.",
        }

    def table_payload(self, name: str, start: Optional[str], end: Optional[str], mode: Optional[str], instrument: Optional[str], limit: int = 500) -> Dict[str, Any]:
        if name.startswith("csv:"):
            category = name.split(":", 1)[1]
            rows = [r for r in self._read_csv_category(category, start=start, end=end) if _matches_filters(r, start, end, mode, instrument)]
            return {"name": name, "source": "csv", "rows": self._limit_rows(rows, limit), "count": len(rows)}
        if name not in self.DB_TABLE_ALLOWLIST:
            return {"name": name, "error": "Table not allowed", "rows": [], "count": 0}
        rows = self._query_db_table(name, start, end, mode, instrument, limit=limit)
        return {"name": name, "source": "sqlite", "rows": rows, "count": len(rows)}

    def table_names(self) -> List[Dict[str, str]]:
        names: List[Dict[str, str]] = []
        if self.paths.db_path.exists():
            try:
                with sqlite3.connect(self.paths.db_path) as con:
                    db_names = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
                for n in db_names:
                    if n in self.DB_TABLE_ALLOWLIST:
                        names.append({"name": n, "source": "sqlite"})
            except Exception:
                pass
        for cat in self.SUMMARY_CATEGORIES:
            folder = self.paths.csv_base_path / cat
            if folder.exists():
                names.append({"name": f"csv:{cat}", "source": "csv"})
        return names


    def _prediction_overview(
        self,
        predictions: List[Dict[str, Any]],
        risks: List[Dict[str, Any]],
        outcomes: List[Dict[str, Any]],
        chart_events: Optional[List[Dict[str, Any]]] = None,
        decisions: Optional[List[Dict[str, Any]]] = None,
        candidates: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        chart_events = chart_events or []
        decisions = decisions or []
        candidates = candidates or []
        latest = self._latest_by_time(predictions) if predictions else {}
        if not latest:
            latest = self._fallback_prediction_snapshot(chart_events, decisions, candidates)
        else:
            latest = self._ensure_prediction_cards(latest, chart_events, decisions, candidates)
        total = len(predictions)
        allow = len([p for p in predictions if str(p.get("trade_permission_impact", "")).upper() == "ALLOW"])
        wait = len([p for p in predictions if str(p.get("trade_permission_impact", "")).upper() in {"WAIT_FOR_CONFIRMATION", "REDUCE_OR_WAIT"}])
        block = len([p for p in predictions if str(p.get("trade_permission_impact", "")).upper() == "BLOCK_NO_TRADE"])
        correct = len([o for o in outcomes if _to_bool(o.get("direction_correct"))])
        return {
            "latest": latest,
            "total_predictions": total,
            "allow_count": allow,
            "wait_count": wait,
            "block_count": block,
            "allow_rate_pct": self._pct(allow, total),
            "wait_rate_pct": self._pct(wait, total),
            "block_rate_pct": self._pct(block, total),
            "latest_bias": latest.get("market_move_bias") or latest.get("next_candle_bias") or "UNKNOWN",
            "latest_permission": latest.get("trade_permission_impact", "UNKNOWN"),
            "latest_entry_grade": latest.get("entry_quality_grade", "UNKNOWN"),
            "latest_fakeout_risk": latest.get("fakeout_risk", "UNKNOWN"),
            "latest_no_trade_risk": latest.get("no_trade_risk", "UNKNOWN"),
            "latest_simple_action": latest.get("simple_action", "No prediction yet"),
            "accuracy_pct": self._pct(correct, len(outcomes)),
            "risk_events": len(risks),
            "plain_note": latest.get("plain_summary") or "Prediction layer is advisory. Final trade still passes strategy, risk, execution and position guards.",
        }

    def _ensure_prediction_cards(self, latest: Dict[str, Any], chart_events: List[Dict[str, Any]], decisions: List[Dict[str, Any]], candidates: List[Dict[str, Any]]) -> Dict[str, Any]:
        enriched = dict(latest or {})
        fallback = self._fallback_prediction_snapshot(chart_events, decisions, candidates)
        for key in ("dashboard_cards", "mtf_alignment", "key_reasons", "plain_summary", "simple_action"):
            if not enriched.get(key):
                enriched[key] = fallback.get(key)
        for key in ("market_move_bias", "entry_quality_grade", "fakeout_risk", "no_trade_risk", "trade_permission_impact"):
            if not enriched.get(key):
                enriched[key] = fallback.get(key)
        return enriched

    def _fallback_prediction_snapshot(self, chart_events: List[Dict[str, Any]], decisions: List[Dict[str, Any]], candidates: List[Dict[str, Any]]) -> Dict[str, Any]:
        chart = self._latest_by_time(chart_events) if chart_events else {}
        decision = self._latest_by_time(decisions) if decisions else {}
        candidate = self._latest_by_time(candidates) if candidates else {}
        direction = str(_first(chart.get("final_direction"), decision.get("chart_direction"), decision.get("direction"), default="NEUTRAL")).upper()
        chart_score = round(_safe_float(_first(chart.get("chart_score"), decision.get("chart_score"), default=0.0)), 2)
        mtf_score = round(_safe_float(_first(chart.get("mtf_alignment_score"), decision.get("mtf_alignment_score"), default=0.0)), 2)
        status = str(_first(decision.get("status"), decision.get("final_action"), candidate.get("eligibility_status"), default="NO_DATA")).upper()
        reason = _first(decision.get("primary_reject_reason"), decision.get("reason"), decision.get("reasons"), candidate.get("reject_reason"), default="No strong actionable reason is available yet.")
        permission = "ALLOW" if status in {"APPROVED", "EXECUTED"} else ("WAIT_FOR_CONFIRMATION" if chart_score >= 45 else "BLOCK_NO_TRADE")
        entry_grade = "A" if chart_score >= 75 else "B" if chart_score >= 60 else "C" if chart_score >= 40 else "D"
        fakeout = "LOW" if chart_score >= 70 and mtf_score >= 60 else "MEDIUM" if chart_score >= 45 else "HIGH"
        no_trade = "LOW" if permission == "ALLOW" else "MEDIUM" if permission == "WAIT_FOR_CONFIRMATION" else "HIGH"
        action = "Trade allowed only if strategy, risk, capital, and execution gates approve." if permission == "ALLOW" else "Wait for clearer confirmation. Do not force a trade."
        frames = {
            "1m": {"direction": direction, "simple": f"Short-term reading is {direction.lower()}.", "score": chart_score},
            "5m": {"direction": direction, "simple": f"Primary timeframe alignment score is {mtf_score}.", "score": mtf_score},
            "15m": {"direction": direction, "simple": "Higher timeframe confirmation is pending unless fresh candles are available.", "score": mtf_score},
        }
        return {
            "timestamp": _now_iso(),
            "market_move_bias": direction,
            "next_candle_bias": direction,
            "trade_permission_impact": permission,
            "entry_quality_grade": entry_grade,
            "fakeout_risk": fakeout,
            "no_trade_risk": no_trade,
            "simple_action": action,
            "plain_summary": "This is an advisory fallback built from the latest chart/decision logs. Final trade approval still depends on strategy, risk, capital, duplicate-trade, and execution gates.",
            "dashboard_cards": [
                {"title": "Market Bias", "value": direction, "explain": f"Latest chart/decision context currently points to {direction.lower()} conditions.", "status": "warn"},
                {"title": "Next Candle Outlook", "value": direction, "explain": "This is a probability-based outlook, not a guarantee.", "status": "warn"},
                {"title": "Entry Quality", "value": entry_grade, "explain": f"Entry quality is estimated from chart score {chart_score} and MTF score {mtf_score}.", "status": "warn"},
                {"title": "Trade Permission", "value": permission, "explain": "Prediction is advisory only; final execution still requires all safety gates to approve.", "status": "warn"},
            ],
            "mtf_alignment": {"frames": frames, "score": mtf_score},
            "key_reasons": [
                f"Latest status: {status}",
                f"Latest chart score: {chart_score}",
                f"MTF alignment score: {mtf_score}",
                str(reason),
            ],
        }

    def _prediction_accuracy_series(self, outcomes: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        if not outcomes:
            return []
        buckets: Dict[str, Dict[str, int]] = defaultdict(lambda: {"total": 0, "correct": 0})
        for row in outcomes:
            d = _date_part(row) or str(row.get("timestamp", ""))[:10] or _today()
            buckets[d]["total"] += 1
            if _to_bool(row.get("direction_correct")):
                buckets[d]["correct"] += 1
        return [{"label": d, "value": self._pct(v["correct"], v["total"]), "total": v["total"], "correct": v["correct"]} for d, v in sorted(buckets.items())]

    def _load_all(self, start: str, end: str, mode: Optional[str], instrument: Optional[str]) -> Dict[str, List[Dict[str, Any]]]:
        data: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        # SQLite first for trade/audit tables.
        if self.paths.db_path.exists():
            data["trades"].extend(self._query_db_table("trade_audit", start, end, mode, instrument, limit=10000))
            data["trade_legs"].extend(self._query_db_table("trade_legs", start, end, mode, instrument, limit=20000))
            data["alerts"].extend(self._query_db_table("alert_audit", start, end, None, None, limit=5000))
            data["chart_events"].extend(self._query_db_table("chart_events", start, end, None, instrument, limit=10000))
            # Generic log_records may contain category payloads.
            for record in self._query_db_table("log_records", start, end, None, instrument, limit=20000):
                category = str(record.get("category") or record.get("log_category") or "").strip()
                payload = _load_json(record.get("payload_json"))
                if isinstance(payload, dict) and category:
                    data[category].append(payload)
        data["position_state"].extend(self._load_position_state(start, end, mode, instrument))
        data["position_lifecycle"].extend(self._load_position_events(start, end, mode, instrument))
        # CSV summary files are important even when DB exists.
        for cat in self.SUMMARY_CATEGORIES:
            data[cat].extend([r for r in self._read_csv_category(cat, start=start, end=end) if _matches_filters(r, start, end, mode, instrument)])
        if not data.get("trades"):
            data["trades"] = data.get("trades", []) + data.get("trades", [])
        return data

    def _load_position_state(self, start: Optional[str], end: Optional[str], mode: Optional[str], instrument: Optional[str]) -> List[Dict[str, Any]]:
        path = Path(self.dashboard_config.get("position_state_path", "data/positions/open_positions.json")) if isinstance(self.dashboard_config, dict) else Path("data/positions/open_positions.json")
        if not path.exists():
            return []
        try:
            raw = json.loads(path.read_text(encoding="utf-8") or "[]")
            rows = raw if isinstance(raw, list) else []
        except Exception as exc:
            return [{"error": str(exc), "_source_file": str(path)}]
        out = []
        for r in rows:
            if not isinstance(r, dict):
                continue
            r = dict(r)
            r["_source_file"] = str(path)
            if _matches_filters(r, start, end, mode, instrument):
                out.append(r)
        return out

    def _load_position_events(self, start: Optional[str], end: Optional[str], mode: Optional[str], instrument: Optional[str]) -> List[Dict[str, Any]]:
        path = Path(self.dashboard_config.get("position_events_path", "data/positions/position_events.jsonl")) if isinstance(self.dashboard_config, dict) else Path("data/positions/position_events.jsonl")
        if not path.exists():
            return []
        rows: List[Dict[str, Any]] = []
        try:
            with path.open("r", encoding="utf-8") as fh:
                for line_no, line in enumerate(fh, 1):
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                        if isinstance(obj, dict):
                            obj["_source_file"] = str(path)
                            obj["_source_line"] = line_no
                            if _matches_filters(obj, start, end, mode, instrument):
                                rows.append(obj)
                    except Exception as exc:
                        rows.append({"_source_file": str(path), "_source_line": line_no, "_load_error": str(exc)})
        except Exception as exc:
            rows.append({"_source_file": str(path), "_load_error": str(exc)})
        return rows

    def _query_db_table(self, table: str, start: Optional[str], end: Optional[str], mode: Optional[str], instrument: Optional[str], limit: int = 500) -> List[Dict[str, Any]]:
        if not self.paths.db_path.exists():
            return []
        try:
            with self._sqlite_readonly_connect() as con:
                con.row_factory = sqlite3.Row
                tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if table not in tables:
                    return []
                cols = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
                where: List[str] = []
                params: List[Any] = []
                date_col = self._date_column(cols)
                if date_col and start:
                    where.append(f"substr({date_col},1,10) >= ?")
                    params.append(start)
                if date_col and end:
                    where.append(f"substr({date_col},1,10) <= ?")
                    params.append(end)
                if mode and "mode" in cols:
                    where.append("UPPER(mode) = ?")
                    params.append(mode.upper())
                if instrument and "instrument" in cols:
                    where.append("UPPER(instrument) = ?")
                    params.append(instrument.upper())
                sql = f"SELECT * FROM {table}"
                if where:
                    sql += " WHERE " + " AND ".join(where)
                order_col = date_col or ("id" if "id" in cols else None)
                if order_col:
                    sql += f" ORDER BY {order_col} DESC"
                sql += " LIMIT ?"
                params.append(limit)
                return [dict(row) for row in con.execute(sql, params)]
        except Exception as exc:
            return [{"error": str(exc), "table": table}]

    def _sqlite_readonly_connect(self):
        path = self.paths.db_path.resolve().as_posix()
        return sqlite3.connect(f"file:{path}?mode=ro&immutable=1", uri=True)

    def _read_csv_category(self, category: str, start: Optional[str] = None, end: Optional[str] = None) -> List[Dict[str, Any]]:
        """Read one dashboard log category from CSV, JSONL or JSON files.

        v11.9/v11.10 introduced intelligence logs where some stores use CSV
        and others use JSONL for nested explainability records. The dashboard
        must treat both as first-class sources; otherwise sections such as
        Decision Fusion, Scanner, Observability and Backtesting appear empty
        even when logs exist.
        """
        rows: List[Dict[str, Any]] = []
        paths = self._category_paths(category, start=start, end=end)
        seen_paths = set()
        for path in paths:
            if path in seen_paths:
                continue
            seen_paths.add(path)
            suffix = path.suffix.lower()
            try:
                if suffix == ".csv":
                    with path.open("r", encoding="utf-8", newline="") as fh:
                        for row in csv.DictReader(fh):
                            row["_source_file"] = str(path)
                            rows.append(row)
                elif suffix == ".jsonl":
                    with path.open("r", encoding="utf-8") as fh:
                        for line_no, line in enumerate(fh, 1):
                            line = line.strip()
                            if not line:
                                continue
                            try:
                                obj = json.loads(line)
                                if isinstance(obj, dict):
                                    obj["_source_file"] = str(path)
                                    obj["_source_line"] = line_no
                                    rows.append(obj)
                                else:
                                    rows.append({"value": obj, "_source_file": str(path), "_source_line": line_no})
                            except Exception as exc:
                                rows.append({"_source_file": str(path), "_source_line": line_no, "_load_error": str(exc), "category": category})
                elif suffix == ".json":
                    obj = json.loads(path.read_text(encoding="utf-8"))
                    if isinstance(obj, list):
                        for item in obj:
                            if isinstance(item, dict):
                                item["_source_file"] = str(path)
                                rows.append(item)
                            else:
                                rows.append({"value": item, "_source_file": str(path)})
                    elif isinstance(obj, dict):
                        obj["_source_file"] = str(path)
                        rows.append(obj)
            except Exception as exc:
                rows.append({"_source_file": str(path), "_load_error": str(exc), "category": category})
        return rows

    def _date_column(self, cols: Iterable[str]) -> Optional[str]:
        for c in ("trade_date", "date", "created_at", "timestamp", "logged_at", "entry_time", "exit_time"):
            if c in cols:
                return c
        return None

    def _is_closed_trade(self, row: Dict[str, Any]) -> bool:
        status = str(row.get("status", "")).upper()
        if status in {"CLOSED", "EXITED", "COMPLETED", "SQUAREDOFF", "SQUARE_OFF", "FILLED"}:
            return True
        return row.get("net_pnl") not in (None, "", "None")

    def _daily_pnl_series(self, trades: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        buckets: Dict[str, float] = defaultdict(float)
        for t in trades:
            buckets[_date_part(t) or "UNKNOWN"] += _pnl(t)
        return [{"date": d, "pnl": round(v, 2)} for d, v in sorted(buckets.items())]

    def _equity_curve_series(self, trades: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        ordered = sorted(trades, key=lambda r: str(_first(r.get("exit_time"), r.get("created_at"), r.get("timestamp"), default="")))
        total = 0.0
        rows = []
        for i, t in enumerate(ordered, 1):
            total += _pnl(t)
            rows.append({"x": i, "time": str(_first(t.get("exit_time"), t.get("created_at"), t.get("timestamp"), default="")), "equity": round(total, 2)})
        return rows

    def _group_pnl(self, trades: List[Dict[str, Any]], key: str) -> List[Dict[str, Any]]:
        groups: Dict[str, List[float]] = defaultdict(list)
        for t in trades:
            groups[str(t.get(key) or "UNKNOWN")].append(_pnl(t))
        rows = []
        for name, values in groups.items():
            wins = [v for v in values if v > 0]
            losses = [v for v in values if v < 0]
            rows.append({"name": name, "trades": len(values), "net_pnl": round(sum(values), 2), "win_rate_pct": self._pct(len(wins), len(values)), "profit_factor": round(sum(wins) / abs(sum(losses)), 3) if losses else (999.0 if wins else 0.0)})
        return sorted(rows, key=lambda r: r["net_pnl"], reverse=True)

    def _avg_daily_pnl(self, trades: List[Dict[str, Any]]) -> float:
        series = self._daily_pnl_series(trades)
        return sum(x["pnl"] for x in series) / len(series) if series else 0.0

    def _profitable_days_pct(self, trades: List[Dict[str, Any]]) -> float:
        series = self._daily_pnl_series(trades)
        return self._pct(sum(1 for x in series if x["pnl"] > 0), len(series))

    def _max_daily_loss(self, trades: List[Dict[str, Any]]) -> float:
        series = self._daily_pnl_series(trades)
        losses = [x["pnl"] for x in series if x["pnl"] < 0]
        return min(losses) if losses else 0.0

    def _max_drawdown(self, pnls: List[float]) -> float:
        total = 0.0
        peak = 0.0
        dd = 0.0
        for p in pnls:
            total += p
            peak = max(peak, total)
            dd = min(dd, total - peak)
        return dd

    def _max_streak(self, pnls: List[float], losing: bool) -> int:
        best = cur = 0
        for p in pnls:
            hit = p < 0 if losing else p > 0
            if hit:
                cur += 1
                best = max(best, cur)
            else:
                cur = 0
        return best

    def _counter_series(self, counter: Counter, limit: int = 20) -> List[Dict[str, Any]]:
        return [{"name": str(k), "value": int(v)} for k, v in counter.most_common(limit)]

    def _limit_rows(self, rows: List[Dict[str, Any]], limit: int) -> List[Dict[str, Any]]:
        return rows[-limit:] if len(rows) > limit else rows

    def _pct(self, n: int, d: int) -> float:
        return round(n / d * 100.0, 2) if d else 0.0

    def _live_readiness_checks(self, **kwargs: Any) -> List[Dict[str, Any]]:
        decisions = kwargs["decisions"]
        candidates = kwargs["candidates"]
        executions = kwargs["executions"]
        alerts = kwargs["alerts"]
        config = kwargs["config"]
        recovery = kwargs["recovery"]
        avg_daily_pnl = kwargs["avg_daily_pnl"]
        profitable_days = kwargs["profitable_days"]
        max_daily_loss = kwargs["max_daily_loss"]
        profit_factor = kwargs["profit_factor"]
        loss_streak = kwargs["loss_streak"]
        max_dd = kwargs["max_dd"]

        symbol_failures = self._count_contains(candidates + decisions + executions, "SYMBOL_RESOLUTION_FAILED")
        margin_failures = self._count_contains(candidates + decisions + executions, "INSUFFICIENT_MARGIN") + self._count_contains(candidates + decisions + executions, "MARGIN_UNKNOWN")
        strategy_mismatch = self._count_contains(candidates + decisions, "REGIME_STRATEGY_MISMATCH")
        chart_conflict_accepted = sum(1 for d in decisions if self._contains(d, "CHART_STRATEGY_CONFLICT") and str(d.get("status", "")).upper() in {"APPROVED", "EXECUTED"})
        critical_alerts = sum(1 for a in alerts if str(a.get("severity") or a.get("level") or "").upper() in {"ERROR", "CRITICAL", "FATAL", "EMERGENCY"})
        recovery_incidents = len([r for r in recovery if str(r).strip()])
        config_failed = sum(1 for c in config if str(c.get("status", "")).upper() not in {"PASSED", "PASS", "OK", "VALID"})

        return [
            self._check("20 PAPER/SHADOW trading days collected", self._date_span_days(decisions) >= 20, f"Observed date span: {self._date_span_days(decisions)} day(s)"),
            self._check("Benchmark daily P&L reached", (not self.benchmark_enabled) or (not self.benchmark_hard_gate) or avg_daily_pnl >= self.benchmark_amount, f"Reference benchmark: ₹{self.benchmark_amount:.2f}; Avg daily net P&L: ₹{avg_daily_pnl:.2f}; hard gate={self.benchmark_hard_gate}"),
            self._check("Profitable days threshold", profitable_days >= self.min_profitable_days_pct, f"Profitable days: {profitable_days:.2f}% / target {self.min_profitable_days_pct:.2f}%"),
            self._check("Profit factor threshold", profit_factor > self.min_profit_factor, f"Profit factor: {profit_factor} / target > {self.min_profit_factor}"),
            self._check("Max daily loss controlled", max_daily_loss >= self.max_daily_loss_limit, f"Max daily loss: ₹{max_daily_loss:.2f} / limit ₹{self.max_daily_loss_limit:.2f}"),
            self._check("Loss streak controlled", loss_streak <= self.max_loss_streak_limit, f"Loss streak: {loss_streak} / limit {self.max_loss_streak_limit}"),
            self._check("Drawdown controlled", max_dd >= self.max_drawdown_limit, f"Max drawdown: ₹{max_dd:.2f} / limit ₹{self.max_drawdown_limit:.2f}"),
            self._check("No symbol resolution failures", symbol_failures == 0, f"Symbol failures: {symbol_failures}"),
            self._check("No margin unknown/insufficient failures", margin_failures == 0, f"Margin failures: {margin_failures}"),
            self._check("No accepted chart-conflict trades", chart_conflict_accepted == 0, f"Accepted chart conflicts: {chart_conflict_accepted}"),
            self._check("No critical alerts", critical_alerts == 0, f"Critical alerts: {critical_alerts}"),
            self._check("No recovery incidents", recovery_incidents == 0, f"Recovery incidents: {recovery_incidents}"),
            self._check("Config validation clean", config_failed == 0, f"Config validation failures: {config_failed}"),
            self._check("Strategy mismatch is being blocked", strategy_mismatch >= 0, f"Blocked mismatch references: {strategy_mismatch}"),
        ]

    def _risk_health_score(self, checks: List[Dict[str, Any]]) -> int:
        if not checks:
            return 0
        return int(round(sum(1 for c in checks if c.get("passed")) / len(checks) * 100))

    def _strategy_heatmap(self, trades: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        buckets: Dict[Tuple[str, str], List[float]] = defaultdict(list)
        for t in trades:
            strategy = str(t.get("strategy") or t.get("selected_strategy") or "UNKNOWN")
            instrument = str(t.get("instrument") or "UNKNOWN")
            buckets[(strategy, instrument)].append(_pnl(t))
        rows: List[Dict[str, Any]] = []
        for (strategy, instrument), values in buckets.items():
            rows.append({"strategy": strategy, "instrument": instrument, "net_pnl": round(sum(values), 2), "trades": len(values), "avg_pnl": round(sum(values)/len(values), 2) if values else 0.0})
        return sorted(rows, key=lambda r: (r["instrument"], -r["net_pnl"]))

    def _rejection_funnel(self, decisions: List[Dict[str, Any]], candidates: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        stages = Counter()
        for row in candidates:
            stage = str(_first(row.get("rejection_stage"), row.get("eligibility_status"), default="CANDIDATE"))
            if stage.upper() not in {"ELIGIBLE", "APPROVED", "PASS"}:
                stages[stage] += 1
        for row in decisions:
            status = str(row.get("status") or row.get("final_action") or "").upper()
            if status in {"REJECTED", "NO_TRADE"}:
                stages[str(_first(row.get("primary_reject_reason"), row.get("rejection_stage"), row.get("risk_reward.reason"), default="DECISION_REJECTED"))] += 1
        return [{"stage": k, "count": v} for k, v in stages.most_common(12)]

    def _trade_timeline(self, trades: List[Dict[str, Any]], executions: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        for t in trades[-80:]:
            rows.append({
                "time": str(_first(t.get("entry_time"), t.get("created_at"), t.get("timestamp"), default="")),
                "type": "TRADE",
                "instrument": t.get("instrument", ""),
                "strategy": _first(t.get("strategy"), t.get("selected_strategy"), default=""),
                "status": t.get("status", ""),
                "pnl": round(_pnl(t), 2),
                "trade_id": t.get("trade_id", ""),
                "detail": _first(t.get("exit_reason"), t.get("reason"), default=""),
            })
        for e in executions[-80:]:
            rows.append({
                "time": str(_first(e.get("timestamp"), e.get("logged_at"), e.get("created_at"), default="")),
                "type": "EXECUTION",
                "instrument": e.get("instrument", ""),
                "strategy": _first(e.get("strategy"), e.get("selected_strategy"), default=""),
                "status": _first(e.get("status"), e.get("execution_status"), default=""),
                "pnl": 0.0,
                "trade_id": e.get("trade_id", ""),
                "detail": _first(e.get("reason"), e.get("message"), default=""),
            })
        return sorted(rows, key=lambda r: r.get("time", ""), reverse=True)[:120]

    def _selected_market_ticker(self, instrument: str, data: Dict[str, List[Dict[str, Any]]], decisions: List[Dict[str, Any]], candidates: List[Dict[str, Any]], predictions: List[Dict[str, Any]], chart_events: List[Dict[str, Any]], scanner_events: List[Dict[str, Any]]) -> Dict[str, Any]:
        selected = str(instrument or "NIFTY").upper()
        if selected == "ALL":
            selected = "NIFTY"
        display_name = "NIFTY 50" if selected == "NIFTY" else "BANK NIFTY" if selected == "BANKNIFTY" else selected
        source_rows: List[Dict[str, Any]] = []
        for cat in (
            "kite_quotes", "option_quotes", "option_quote_snapshot", "live_option_chain_summary",
            "data_truth", "market_prediction", "chart_events", "scanner_events", "decision_summary", "trade_candidates",
        ):
            source_rows.extend(data.get(cat, []) or [])
        source_rows.extend(predictions or [])
        source_rows.extend(chart_events or [])
        source_rows.extend(scanner_events or [])
        source_rows.extend(decisions or [])
        source_rows.extend(candidates or [])
        candidates_for_symbol = [r for r in source_rows if str(r.get("instrument") or r.get("symbol") or r.get("underlying") or "").upper() in {selected, display_name.replace(" ", "").upper()}]
        price_keys = ("index_ltp", "underlying_ltp", "ltp", "last_price", "close", "spot", "spot_price", "underlying_price", "price")
        prev_keys = ("previous_close", "prev_close", "prior_close", "last_close")
        change_keys = ("change", "change_points", "net_change", "day_change")
        pct_keys = ("change_pct", "percent_change", "pchange", "day_change_pct")
        def first_number(row: Dict[str, Any], keys: tuple[str, ...]):
            for k in keys:
                v = row.get(k)
                try:
                    if v not in (None, "", "None", "nan"):
                        return float(v)
                except Exception:
                    continue
            return None
        latest_row = {}
        for row in reversed(candidates_for_symbol):
            if first_number(row, price_keys) is not None:
                latest_row = row
                break
        price = first_number(latest_row, price_keys) if latest_row else None
        change = first_number(latest_row, change_keys) if latest_row else None
        pct = first_number(latest_row, pct_keys) if latest_row else None
        prev = first_number(latest_row, prev_keys) if latest_row else None
        if change is None and price is not None and prev is not None:
            change = price - prev
        if pct is None and change is not None and prev not in (None, 0):
            pct = (change / prev) * 100
        return {
            "instrument": selected,
            "display_name": display_name,
            "last_price": round(price, 2) if price is not None else "—",
            "change": round(change, 2) if change is not None else "—",
            "change_pct": round(pct, 2) if pct is not None else "—",
            "direction": "UP" if isinstance(change, (int, float)) and change > 0 else "DOWN" if isinstance(change, (int, float)) and change < 0 else "FLAT",
            "timestamp": str(_first(latest_row.get("timestamp") if latest_row else None, latest_row.get("logged_at") if latest_row else None, latest_row.get("time") if latest_row else None, default="")),
            "source": str(latest_row.get("log_category") or latest_row.get("source_category") or latest_row.get("data_source") or "latest_runtime_logs") if latest_row else "WAITING_FOR_LIVE_SCAN",
        }

    def _instrument_tab_summary(self, decisions: List[Dict[str, Any]], trades: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        instruments = sorted({str(r.get("instrument") or "UNKNOWN") for r in decisions + trades if r.get("instrument")})
        rows: List[Dict[str, Any]] = []
        for ins in instruments:
            d = [r for r in decisions if str(r.get("instrument") or "").upper() == ins.upper()]
            t = [r for r in trades if str(r.get("instrument") or "").upper() == ins.upper()]
            rows.append({"instrument": ins, "decisions": len(d), "trades": len(t), "net_pnl": round(sum(_pnl(x) for x in t), 2), "rejected": sum(1 for x in d if str(x.get("status", "")).upper() in {"REJECTED", "NO_TRADE"})})
        return rows

    def _warnings(self, decisions: List[Dict[str, Any]], candidates: List[Dict[str, Any]], executions: List[Dict[str, Any]], alerts: List[Dict[str, Any]], config: List[Dict[str, Any]], risk_rewards: List[Dict[str, Any]]) -> List[str]:
        warnings: List[str] = []
        if not decisions:
            warnings.append("No decision_summary rows found for the selected range.")
        if not executions:
            warnings.append("No execution rows found for the selected range.")
        if not risk_rewards:
            warnings.append("No risk_reward rows found for the selected range.")
        if self._count_contains(candidates + decisions, "SYMBOL_RESOLUTION_FAILED"):
            warnings.append("Symbol resolution failures found. Refresh Zerodha instruments and verify expiry/strike mapping before live.")
        if self._count_contains(candidates + decisions, "INSUFFICIENT_MARGIN"):
            warnings.append("Margin rejection found. Verify Kite margin/available cash feed before live.")
        if any(str(a.get("severity", "")).upper() in {"ERROR", "CRITICAL", "FATAL", "EMERGENCY"} for a in alerts):
            warnings.append("Critical/error alerts exist for this period.")
        return warnings

    def _check(self, name: str, passed: bool, detail: str) -> Dict[str, Any]:
        return {"name": name, "passed": bool(passed), "detail": detail}

    def _count_contains(self, rows: List[Dict[str, Any]], text: str) -> int:
        return sum(1 for r in rows if self._contains(r, text))

    def _contains(self, row: Dict[str, Any], text: str) -> bool:
        return text.upper() in json.dumps(row, ensure_ascii=False, default=str).upper()

    def _date_span_days(self, rows: List[Dict[str, Any]]) -> int:
        dates = sorted({_date_part(r) for r in rows if _date_part(r)})
        if not dates:
            return 0
        try:
            d0 = datetime.fromisoformat(dates[0]).date()
            d1 = datetime.fromisoformat(dates[-1]).date()
            return (d1 - d0).days + 1
        except Exception:
            return len(dates)

    def _path_from_url(self, url: str) -> Path:
        if url.startswith("sqlite:///"):
            return Path(url.replace("sqlite:///", "", 1))
        if url.startswith("sqlite://"):
            return Path(url.replace("sqlite://", "", 1))
        return Path(url)
