"""Metadata-driven dashboard page registry foundation.

Phase 3 keeps the existing monolithic dashboard shell working while adding an
additive registry that future phases can use for page-wise renderers, sidebar
metadata, search, permissions, exports, and empty-state contracts.

The registry must remain UI/data safe:
- no broker/Kite calls
- no decision-pipeline imports
- no trading side effects
- no fake data generation
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Iterable

from optionedge_ai.realtime_dashboard.auth.rbac import DashboardRole, normalize_role, role_allows_page

from optionedge_ai.realtime_dashboard.page_renderers.decision_truth_page import (
    render_decision_truth_page,
)
from optionedge_ai.realtime_dashboard.page_renderers.unified_daily_cockpit_page import (
    render_unified_daily_cockpit_page,
)
from optionedge_ai.realtime_dashboard.page_renderers.execution_truth_page import (
    render_execution_truth_page,
)
from optionedge_ai.realtime_dashboard.page_renderers.position_risk_page import (
    render_position_risk_page,
)
from optionedge_ai.realtime_dashboard.page_renderers.option_chain_pro_page import (
    render_option_chain_pro_page,
)
from optionedge_ai.realtime_dashboard.page_renderers.strategy_scenario_page import (
    render_strategy_scenario_page,
)
from optionedge_ai.realtime_dashboard.page_renderers.backtest_replay_trust_page import (
    render_backtest_replay_trust_page,
)
from optionedge_ai.realtime_dashboard.page_renderers.trade_review_journal_page import (
    render_trade_review_journal_page,
)
from optionedge_ai.realtime_dashboard.page_renderers.alert_center_page import (
    render_alert_center_page,
)
from optionedge_ai.realtime_dashboard.page_renderers.dashboard_guidance_page import (
    render_dashboard_guidance_page,
)
from optionedge_ai.realtime_dashboard.page_renderers.production_readiness_page import (
    render_production_readiness_page,
)
from optionedge_ai.realtime_dashboard.page_renderers.paper_market_day_validation_page import (
    render_paper_market_day_validation_page,
)
from optionedge_ai.realtime_dashboard.page_renderers.professional_latency_architecture_page import (
    render_professional_latency_architecture_page,
)
from optionedge_ai.realtime_dashboard.page_renderers.zone_oi_flow_page import (
    render_zone_oi_flow_page,
)
from optionedge_ai.realtime_dashboard.page_renderers.runtime_control_page import (
    render_runtime_control_page,
)
from optionedge_ai.realtime_dashboard.page_renderers.config_governance_page import (
    render_config_governance_page,
)
from optionedge_ai.realtime_dashboard.auth.user_rights_page import render_user_rights_page
from optionedge_ai.realtime_dashboard.page_renderers.institutional_terminal_pages import (
    render_trading_war_room_page,
    render_backtest_trade_autopsy_page,
)
from optionedge_ai.realtime_dashboard.page_renderers.zone_oi_visibility_pages import (
    render_zone_oi_overview_page,
    render_zone_oi_decision_explanation_page,
    render_call_put_writing_monitor_page,
    render_trap_orderflow_risk_monitor_page,
    render_zone_oi_exit_impact_page,
    render_zone_oi_risk_governance_page,
    render_zone_oi_backtest_replay_page,
    render_zone_oi_data_truth_page,
)

Renderer = Callable[[dict | None], str]


@dataclass(frozen=True)
class DashboardPageDefinition:
    """Declarative metadata for one dashboard page."""

    page_id: str
    nav_group: str
    title: str
    icon: str
    renderer_name: str
    data_contract_key: str
    supports_selected_symbol: bool = True
    supports_empty_state: bool = True
    export_key: str = ""
    aliases: tuple[str, ...] = field(default_factory=tuple)
    keywords: tuple[str, ...] = field(default_factory=tuple)
    description: str = ""
    safety_level: str = "normal"
    required_roles: tuple[str, ...] = field(default_factory=tuple)
    visibility_mode: str = "default"
    admin_only: bool = False
    audit_access_required: bool = False
    trading_permission_required: bool = False
    diagnostics_permission_required: bool = False
    nav_display_policy: str = "show_when_allowed"


def _render_user_rights_from_context(context: dict | None = None) -> str:
    data = context or {}
    return render_user_rights_page(
        users=data.get("users", []),
        current_role=str(data.get("current_role", "ADMIN")),
        session_audit_path=data.get("session_audit_path"),
        config_audit_path=data.get("config_audit_path"),
    )


def _render_strategy_builder_page(context: dict | None = None) -> str:
    return (
        '<section id="page-strategybuilder" class="page registryPage" data-registry-page="strategybuilder">'
        '<div class="title"><div><h1>Strategy Builder + Backtest</h1>'
        '<p>Build a scanner-to-strategy idea and validate it with replay before paper/live deployment.</p>'
        '</div></div>'
        '<div class="pageActions">'
        '<button class="downloadBtn" onclick="downloadDashboardPage(\'strategy_builder_backtest\')">Download this page data</button>'
        '<button class="downloadBtn" onclick="runDateBacktest();showPage(\'datebacktest\')">Run Date Replay</button>'
        '</div>'
        '<div class="grid two">'
        '<div class="proPanel"><h3>Strategy Builder Configuration</h3><div id="strategyBuilderFields" class="tableWrap proTable"></div></div>'
        '<div class="proPanel"><h3>Trade Readiness</h3><div id="strategyBuilderReadiness" class="tableWrap proTable"></div></div>'
        '</div>'
        '<div class="grid two" style="margin-top:14px">'
        '<div class="proPanel"><h3>Latency By Layer</h3><div id="strategyBuilderLatency" class="tableWrap proTable"></div></div>'
        '<div class="proPanel"><h3>Backtest / Replay Results</h3><div id="strategyBuilderResults" class="tableWrap proTable"></div></div>'
        '</div>'
        '</section>'
    )


def _render_legacy_dashboard_page(context: dict | None = None) -> str:
    """Safe renderer for legacy HTML sections bound to the page API contract.

    The live dashboard keeps the existing static section for these pages. This
    renderer gives tests/API callers a valid registry-backed HTML container
    without replacing the established page layout in the browser.
    """

    data = context or {}
    raw_page_id = str(data.get("page_id") or "legacy").strip().lower()
    page_id = "".join(ch for ch in raw_page_id if ch.isalnum() or ch in "_-") or "legacy"
    title = str(data.get("title") or page_id.replace("_", " ").title())
    return (
        f'<section id="page-{page_id}" class="page registryPage legacyBoundPage" '
        f'data-registry-page="{page_id}" data-render-policy="preserve-existing-layout">'
        '<div class="title"><div>'
        f"<h1>{title}</h1>"
        "<p>Page-specific API contract is bound. Existing dashboard layout is preserved.</p>"
        "</div></div>"
        '<div class="proPanel"><h3>Page API Contract</h3>'
        '<div class="note">This legacy dashboard page loads through /api/dashboard/page/{page_id} '
        "and never falls back to the full dashboard summary.</div></div>"
        "</section>"
    )


_RENDERERS: dict[str, Renderer] = {
    "render_trading_war_room_page": render_trading_war_room_page,
    "render_backtest_trade_autopsy_page": render_backtest_trade_autopsy_page,
    "render_decision_truth_page": render_decision_truth_page,
    "render_unified_daily_cockpit_page": render_unified_daily_cockpit_page,
    "render_execution_truth_page": render_execution_truth_page,
    "render_position_risk_page": render_position_risk_page,
    "render_option_chain_pro_page": render_option_chain_pro_page,
    "render_strategy_scenario_page": render_strategy_scenario_page,
    "render_backtest_replay_trust_page": render_backtest_replay_trust_page,
    "render_trade_review_journal_page": render_trade_review_journal_page,
    "render_alert_center_page": render_alert_center_page,
    "render_dashboard_guidance_page": render_dashboard_guidance_page,
    "render_production_readiness_page": render_production_readiness_page,
    "render_paper_market_day_validation_page": render_paper_market_day_validation_page,
    "render_professional_latency_architecture_page": render_professional_latency_architecture_page,
    "render_zone_oi_flow_page": render_zone_oi_flow_page,
    "render_zone_oi_overview_page": render_zone_oi_overview_page,
    "render_zone_oi_decision_explanation_page": render_zone_oi_decision_explanation_page,
    "render_call_put_writing_monitor_page": render_call_put_writing_monitor_page,
    "render_trap_orderflow_risk_monitor_page": render_trap_orderflow_risk_monitor_page,
    "render_zone_oi_exit_impact_page": render_zone_oi_exit_impact_page,
    "render_zone_oi_risk_governance_page": render_zone_oi_risk_governance_page,
    "render_zone_oi_backtest_replay_page": render_zone_oi_backtest_replay_page,
    "render_zone_oi_data_truth_page": render_zone_oi_data_truth_page,
    "render_user_rights_page": _render_user_rights_from_context,
    "render_strategy_builder_page": _render_strategy_builder_page,
    "render_legacy_dashboard_page": _render_legacy_dashboard_page,
    "render_runtime_control_page": render_runtime_control_page,
    "render_config_governance_page": render_config_governance_page,
}

_PAGES: tuple[DashboardPageDefinition, ...] = (

    DashboardPageDefinition(
        page_id="tradingwarroom",
        nav_group="COMMAND",
        title="Trading War Room / Command Center",
        icon="terminal",
        renderer_name="render_trading_war_room_page",
        data_contract_key="trading_war_room",
        supports_selected_symbol=True,
        supports_empty_state=True,
        export_key="trading_war_room",
        aliases=("command center", "trading war room", "daily command", "action dashboard"),
        keywords=("decision journey", "strategy construction", "pricing truth", "risk status", "broker truth", "published truth"),
        description="Compact institutional command-center page based on the uploaded design reference. Read-only; consumes published truth only.",
        safety_level="read_only_command_center",
        required_roles=("ADMIN", "TRADER", "VIEWER", "DEVELOPER_SUPPORT"),
    ),
    DashboardPageDefinition(
        page_id="backtestautopsy",
        nav_group="BACKTEST & REPLAY",
        title="Backtest Truth & Trade Autopsy",
        icon="autopsy",
        renderer_name="render_backtest_trade_autopsy_page",
        data_contract_key="backtest_trade_autopsy",
        supports_selected_symbol=True,
        supports_empty_state=True,
        export_key="backtest_trade_autopsy",
        aliases=("trade autopsy", "backtest truth", "loss attribution", "proxy backtest"),
        keywords=("proxy", "partial option data", "premium pnl", "loss reason", "recommendation", "timeline"),
        description="Backtest truth and loss attribution page. Makes proxy/partial premium data warnings prominent and action-oriented.",
        safety_level="read_only_backtest_truth",
        required_roles=("ADMIN", "TRADER", "VIEWER", "AUDITOR", "DEVELOPER_SUPPORT"),
    ),
    DashboardPageDefinition(
        page_id="commandcockpit",
        nav_group="Command Center",
        title="Unified Daily Trading Cockpit",
        icon="🎯",
        renderer_name="render_unified_daily_cockpit_page",
        data_contract_key="unified_daily_cockpit",
        supports_selected_symbol=True,
        supports_empty_state=True,
        export_key="unified_daily_cockpit",
        aliases=("daily cockpit", "command cockpit", "command center", "daily trading cockpit", "action first dashboard"),
        keywords=(
            "market state", "data truth", "broker truth", "runtime status", "active position",
            "final decision", "why", "next action", "risk capital", "alerts", "latency", "drilldown",
        ),
        description=(
            "Primary action-first daily trading cockpit. Aggregates already-published snapshots for current market state, "
            "runtime, decision truth, positions, risk/capital, alerts, latency and drilldown links without recomputing decisions."
        ),
        safety_level="daily_command_read_only",
        required_roles=("ADMIN", "TRADER", "VIEWER", "DEVELOPER_SUPPORT"),
        visibility_mode="role_aware_optional",
        admin_only=False,
        audit_access_required=False,
        trading_permission_required=False,
        diagnostics_permission_required=False,
        nav_display_policy="show_when_allowed",
    ),

    DashboardPageDefinition(
        page_id="executiontruth",
        nav_group="Trades & Execution",
        title="Execution Truth / Order Blotter",
        icon="📋",
        renderer_name="render_execution_truth_page",
        data_contract_key="execution_truth",
        supports_selected_symbol=True,
        supports_empty_state=True,
        export_key="execution_truth_order_blotter",
        aliases=("execution truth", "order blotter", "order lifecycle", "fill verification", "protection status", "broker sync", "slippage truth"),
        keywords=(
            "planned orders", "submitted orders", "broker acknowledgement", "fills", "partial fills",
            "rejected", "cancelled", "protection", "sl target", "broker sync", "slippage", "unsafe execution",
        ),
        description=(
            "Read-only institutional order blotter that consolidates already-published execution, "
            "order lifecycle, fill verification, protection verification, broker sync and slippage truth rows."
        ),
        safety_level="execution_truth_read_only",
        required_roles=("ADMIN", "TRADER", "VIEWER", "DEVELOPER_SUPPORT"),
        visibility_mode="role_aware_optional",
        admin_only=False,
        audit_access_required=False,
        trading_permission_required=False,
        diagnostics_permission_required=False,
        nav_display_policy="show_when_allowed",
    ),

    DashboardPageDefinition(
        page_id="positionrisk",
        nav_group="Trades & Execution",
        title="Position Risk Monitor",
        icon="📈",
        renderer_name="render_position_risk_page",
        data_contract_key="position_risk",
        supports_selected_symbol=True,
        supports_empty_state=True,
        export_key="position_risk_monitor",
        aliases=("position risk", "payoff", "risk profile", "open position risk", "greeks risk", "pnl separation"),
        keywords=(
            "entry spread", "current spread", "unrealized pnl", "booked pnl", "max profit", "max loss",
            "breakeven", "theta burn", "iv crush", "sl target", "protection", "payoff", "scenario",
        ),
        description=(
            "Read-only professional position risk monitor that consolidates already-published position, "
            "execution, exit, Greeks and strategy truth rows with payoff/scenario output only when published legs exist."
        ),
        safety_level="position_risk_read_only",
        required_roles=("ADMIN", "TRADER", "VIEWER", "DEVELOPER_SUPPORT"),
        visibility_mode="role_aware_optional",
        admin_only=False,
        audit_access_required=False,
        trading_permission_required=False,
        diagnostics_permission_required=False,
        nav_display_policy="show_when_allowed",
    ),


    DashboardPageDefinition(
        page_id="optionchainpro",
        nav_group="Options Intelligence",
        title="Option Chain Pro",
        icon="🧬",
        renderer_name="render_option_chain_pro_page",
        data_contract_key="option_chain_pro",
        supports_selected_symbol=True,
        supports_empty_state=True,
        export_key="option_chain_pro",
        aliases=("option chain pro", "option chain", "ce pe ladder", "greeks", "oi", "iv", "strike ladder"),
        keywords=(
            "option chain", "bid ask", "ltp", "volume", "open interest", "oi change",
            "implied volatility", "greeks", "delta", "gamma", "theta", "vega",
            "spread", "depth", "freshness", "liquidity", "atm", "expiry", "tradeability",
        ),
        description=(
            "Read-only professional CE/PE option-chain ladder backed by already-published option-chain, "
            "OI, Greeks, IV, liquidity and freshness truth rows. No broker fetch is performed by the dashboard page."
        ),
        safety_level="option_chain_read_only",
        required_roles=("ADMIN", "TRADER", "VIEWER", "DEVELOPER_SUPPORT"),
        visibility_mode="role_aware_optional",
        admin_only=False,
        audit_access_required=False,
        trading_permission_required=False,
        diagnostics_permission_required=False,
        nav_display_policy="show_when_allowed",
    ),


    DashboardPageDefinition(
        page_id="zoneoiflow",
        nav_group="Options Intelligence",
        title="Zone + OI Flow Intelligence",
        icon="🧭",
        renderer_name="render_zone_oi_flow_page",
        data_contract_key="zone_oi_flow_intelligence",
        supports_selected_symbol=True,
        supports_empty_state=True,
        export_key="zone_oi_flow_intelligence",
        aliases=("zone oi flow", "supply demand", "oi buildup", "call writing", "put writing", "short covering", "trap risk"),
        keywords=(
            "supply zone", "demand zone", "zone freshness", "retest", "flip", "invalidation",
            "long buildup", "short buildup", "short covering", "long unwinding",
            "call writing", "put writing", "call unwinding", "put unwinding", "trap risk", "confluence",
        ),
        description=(
            "Read-only institutional supply/demand + OI/options-flow confluence page backed by already-published "
            "candle, option-chain and decision truth rows. No broker fetch, historical fetch, order send or decision recompute is performed."
        ),
        safety_level="zone_oi_flow_read_only",
        required_roles=("ADMIN", "TRADER", "VIEWER", "DEVELOPER_SUPPORT"),
        visibility_mode="role_aware_optional",
        admin_only=False,
        audit_access_required=False,
        trading_permission_required=False,
        diagnostics_permission_required=False,
        nav_display_policy="show_when_allowed",
    ),

    DashboardPageDefinition(
        page_id="strategybuilder",
        nav_group="DECISION & RISK",
        title="Strategy Builder + Backtest",
        icon="strategy",
        renderer_name="render_strategy_builder_page",
        data_contract_key="strategy_builder_backtest",
        supports_selected_symbol=True,
        supports_empty_state=True,
        export_key="strategy_builder_backtest",
        aliases=("strategy builder", "scanner strategy builder", "builder backtest", "strategy readiness"),
        keywords=(
            "strategy builder",
            "live data readiness",
            "symbol resolution",
            "selected leg executable",
            "mtf readiness",
            "risk readiness",
            "latency",
            "backtest",
            "replay",
        ),
        description=(
            "Read-only strategy-builder readiness and replay page backed by published rows. "
            "It separates analysis availability from trade eligibility and does not recompute decisions."
        ),
        safety_level="strategy_builder_read_only",
        required_roles=("ADMIN", "TRADER", "VIEWER", "DEVELOPER_SUPPORT"),
        visibility_mode="role_aware_optional",
        admin_only=False,
        audit_access_required=False,
        trading_permission_required=False,
        diagnostics_permission_required=False,
        nav_display_policy="show_when_allowed",
    ),




    DashboardPageDefinition(
        page_id="zoneoioverview",
        nav_group="MARKET & DATA",
        title="Zone/OI/Flow Intelligence Overview",
        icon="▧",
        renderer_name="render_zone_oi_overview_page",
        data_contract_key="zone_oi_flow_intelligence",
        supports_selected_symbol=True,
        supports_empty_state=True,
        export_key="zone_oi_flow_intelligence_overview",
        aliases=("zone oi overview", "supply demand overview", "oi flow overview", "zone confluence"),
        keywords=("zone", "demand", "supply", "oi", "writing", "unwinding", "covering", "fakeout", "trap", "confluence", "volume", "risk governance", "exit"),
        description="Professional overview of all Zone/OI/Flow published truth with no decision recompute.",
        safety_level="zone_oi_read_only",
        required_roles=("ADMIN", "TRADER", "VIEWER", "AUDITOR", "DEVELOPER_SUPPORT"),
    ),
    DashboardPageDefinition(
        page_id="zoneoidecision",
        nav_group="DECISION & RISK",
        title="Zone/OI Decision Explanation",
        icon="✓",
        renderer_name="render_zone_oi_decision_explanation_page",
        data_contract_key="zone_oi_flow_intelligence",
        supports_selected_symbol=True,
        supports_empty_state=True,
        export_key="zone_oi_decision_explanation",
        aliases=("zone oi decision", "what why next action", "decision explanation"),
        keywords=("zone", "oi", "decision", "why approved", "why rejected", "why waiting", "gate", "timeline", "next action"),
        description="What/Why/Next Action explanation for Zone/OI influence on final decision.",
        safety_level="zone_oi_read_only",
        required_roles=("ADMIN", "TRADER", "VIEWER", "AUDITOR", "DEVELOPER_SUPPORT"),
    ),
    DashboardPageDefinition(
        page_id="callputwriting",
        nav_group="MARKET & DATA",
        title="Call/Put Writing & Covering Monitor",
        icon="↕",
        renderer_name="render_call_put_writing_monitor_page",
        data_contract_key="zone_oi_flow_intelligence",
        supports_selected_symbol=True,
        supports_empty_state=True,
        export_key="call_put_writing_covering_monitor",
        aliases=("call put writing", "short covering", "unwinding", "oi build-up"),
        keywords=("call writing", "put writing", "call unwinding", "put unwinding", "short covering", "long buildup", "short buildup", "covering", "oi wall"),
        description="Dedicated monitor for CE/PE writing, unwinding and covering classification.",
        safety_level="zone_oi_read_only",
        required_roles=("ADMIN", "TRADER", "VIEWER", "AUDITOR", "DEVELOPER_SUPPORT"),
    ),
    DashboardPageDefinition(
        page_id="traporderflow",
        nav_group="DECISION & RISK",
        title="Trap/Fakeout & Order-flow Risk Monitor",
        icon="⚠",
        renderer_name="render_trap_orderflow_risk_monitor_page",
        data_contract_key="zone_oi_flow_intelligence",
        supports_selected_symbol=True,
        supports_empty_state=True,
        export_key="trap_orderflow_risk_monitor",
        aliases=("trap fakeout", "order flow", "volume confirmation", "covering only risk"),
        keywords=("trap", "fakeout", "fake breakout", "fake breakdown", "failed orb", "failed vwap", "failed cpr", "volume", "orderflow", "absorption", "delta divergence"),
        description="Trap/fakeout and order-flow risk page backed by published confluence rows.",
        safety_level="zone_oi_read_only",
        required_roles=("ADMIN", "TRADER", "VIEWER", "AUDITOR", "DEVELOPER_SUPPORT"),
    ),
    DashboardPageDefinition(
        page_id="zoneoiexitimpact",
        nav_group="DECISION & RISK",
        title="Zone/OI Exit Impact Monitor",
        icon="↘",
        renderer_name="render_zone_oi_exit_impact_page",
        data_contract_key="zone_oi_flow_intelligence",
        supports_selected_symbol=True,
        supports_empty_state=True,
        export_key="zone_oi_exit_impact_monitor",
        aliases=("zone oi exit", "exit impact", "spread collapse", "oi flip"),
        keywords=("exit", "zone", "oi", "opposing zone", "spread value", "premium collapse", "oi flip", "protection", "fill verified"),
        description="Zone/OI impact on open trade exit readiness and escalation reason.",
        safety_level="exit_read_only",
        required_roles=("ADMIN", "TRADER", "VIEWER", "AUDITOR", "DEVELOPER_SUPPORT"),
    ),
    DashboardPageDefinition(
        page_id="zoneoiriskgov",
        nav_group="DECISION & RISK",
        title="Zone/OI Risk Governance",
        icon="▣",
        renderer_name="render_zone_oi_risk_governance_page",
        data_contract_key="zone_oi_flow_intelligence",
        supports_selected_symbol=True,
        supports_empty_state=True,
        export_key="zone_oi_risk_governance",
        aliases=("zone oi risk governance", "non strong governance", "strategy governance"),
        keywords=("risk governance", "small capital", "max loss", "margin", "short premium", "same day", "theta", "bid ask", "oi data unsafe", "zone rr"),
        description="Governance panel for Zone/OI non-strong strategy areas and missing fields.",
        safety_level="risk_read_only",
        required_roles=("ADMIN", "TRADER", "VIEWER", "AUDITOR", "DEVELOPER_SUPPORT"),
    ),
    DashboardPageDefinition(
        page_id="zoneoireplay",
        nav_group="BACKTEST & REPLAY",
        title="Zone/OI Backtest & Replay Visibility",
        icon="↺",
        renderer_name="render_zone_oi_backtest_replay_page",
        data_contract_key="zone_oi_flow_intelligence",
        supports_selected_symbol=True,
        supports_empty_state=True,
        export_key="zone_oi_backtest_replay_visibility",
        aliases=("zone oi replay", "candle wise zone", "candle wise oi", "backtest zone oi"),
        keywords=("backtest", "replay", "candle", "zone state", "oi state", "writing", "unwinding", "covering", "decision impact", "bad trade", "missed trade"),
        description="Candle-wise replay visibility for Zone/OI/Flow signals and exit reaction.",
        safety_level="replay_read_only",
        required_roles=("ADMIN", "TRADER", "VIEWER", "AUDITOR", "DEVELOPER_SUPPORT"),
    ),
    DashboardPageDefinition(
        page_id="zoneoidatatruth",
        nav_group="DATA TRUTH & BROKER TRUTH",
        title="Zone/OI Data Truth Coverage",
        icon="◆",
        renderer_name="render_zone_oi_data_truth_page",
        data_contract_key="zone_oi_flow_intelligence",
        supports_selected_symbol=True,
        supports_empty_state=True,
        export_key="zone_oi_data_truth_coverage",
        aliases=("zone oi data truth", "oi snapshot availability", "zone data quality"),
        keywords=("data truth", "oi snapshots", "stale", "missing", "partial", "multi snapshot", "zone candles", "coverage", "no fake"),
        description="Data quality, coverage and no-fabrication proof for Zone/OI dashboard inputs.",
        safety_level="data_truth_read_only",
        required_roles=("ADMIN", "TRADER", "VIEWER", "AUDITOR", "DEVELOPER_SUPPORT"),
    ),

    DashboardPageDefinition(
        page_id="strategyscenario",
        nav_group="Options Intelligence",
        title="Strategy Payoff + Scenario Matrix",
        icon="📊",
        renderer_name="render_strategy_scenario_page",
        data_contract_key="strategy_scenario",
        supports_selected_symbol=True,
        supports_empty_state=True,
        export_key="strategy_scenario_matrix",
        aliases=("strategy payoff", "scenario matrix", "payoff matrix", "strategy scenario", "strategy risk"),
        keywords=(
            "strategy payoff", "scenario matrix", "max profit", "max loss", "breakeven",
            "probability of profit", "expected value", "iv shift", "theta decay", "greeks impact",
        ),
        description=(
            "Read-only professional strategy payoff and scenario matrix view backed by already-published "
            "strategy, leg, option-chain, Greeks/IV and position rows. No broker fetch or decision recompute is performed."
        ),
        safety_level="strategy_scenario_read_only",
        required_roles=("ADMIN", "TRADER", "VIEWER", "DEVELOPER_SUPPORT"),
        visibility_mode="role_aware_optional",
        admin_only=False,
        audit_access_required=False,
        trading_permission_required=False,
        diagnostics_permission_required=False,
        nav_display_policy="show_when_allowed",
    ),


    DashboardPageDefinition(
        page_id="backtestreplaytrust",
        nav_group="Review & Backtest",
        title="Backtest Replay Pro / Replay Trust",
        icon="🧪",
        renderer_name="render_backtest_replay_trust_page",
        data_contract_key="backtest_replay_trust",
        supports_selected_symbol=True,
        supports_empty_state=True,
        export_key="backtest_replay_trust",
        aliases=("backtest replay trust", "real option replay", "replay trust", "option premium replay", "index proxy warning"),
        keywords=(
            "backtest", "replay", "real option premium", "partial option premium", "index proxy",
            "data quality", "manifest", "option coverage", "candle coverage", "trust warning", "pnl trusted",
        ),
        description=(
            "Read-only professional replay trust UX backed by already-published backtest, replay, "
            "option premium, decision truth and manifest rows. No broker fetch or historical fetch is performed."
        ),
        safety_level="backtest_replay_trust_read_only",
        required_roles=("ADMIN", "TRADER", "VIEWER", "DEVELOPER_SUPPORT"),
        visibility_mode="role_aware_optional",
        admin_only=False,
        audit_access_required=False,
        trading_permission_required=False,
        diagnostics_permission_required=False,
        nav_display_policy="show_when_allowed",
    ),


    DashboardPageDefinition(
        page_id="tradereviewjournal",
        nav_group="Review & Backtest",
        title="Trade Review Journal",
        icon="📓",
        renderer_name="render_trade_review_journal_page",
        data_contract_key="trade_review_journal",
        supports_selected_symbol=True,
        supports_empty_state=True,
        export_key="trade_review_journal",
        aliases=("trade review", "trade journal", "loss reason", "post trade analytics", "improvement action"),
        keywords=(
            "closed trades", "open unrealized", "booked pnl", "loss reason", "premium decay",
            "slippage", "protection", "fill verified", "replay truth", "improvement action",
        ),
        description=(
            "Read-only professional trade review journal backed by already-published trade, decision, "
            "execution, position, replay and loss attribution rows. No broker fetch or historical fetch is performed."
        ),
        safety_level="trade_review_read_only",
        required_roles=("ADMIN", "TRADER", "VIEWER", "DEVELOPER_SUPPORT"),
        visibility_mode="role_aware_optional",
        admin_only=False,
        audit_access_required=False,
        trading_permission_required=False,
        diagnostics_permission_required=False,
        nav_display_policy="show_when_allowed",
    ),


    DashboardPageDefinition(
        page_id="alertcenter",
        nav_group="System & Diagnostics",
        title="Alert Center / Siren Intelligence",
        icon="🚨",
        renderer_name="render_alert_center_page",
        data_contract_key="alert_center",
        supports_selected_symbol=True,
        supports_empty_state=True,
        export_key="alert_center_siren_intelligence",
        aliases=("alert center", "siren", "notification intelligence", "telegram policy", "critical alerts"),
        keywords=(
            "critical alerts", "siren", "telegram", "popup", "muted", "snoozed",
            "acknowledged", "notification policy", "critical pulse alarm", "chart attachment",
        ),
        description=(
            "Read-only alert center and siren intelligence page backed by already-published alert, "
            "audit, runtime, execution and risk rows. It classifies siren/Telegram/popup eligibility without sending notifications."
        ),
        safety_level="alert_center_read_only",
        required_roles=("ADMIN", "TRADER", "VIEWER", "DEVELOPER_SUPPORT"),
        visibility_mode="role_aware_optional",
        admin_only=False,
        audit_access_required=False,
        trading_permission_required=False,
        diagnostics_permission_required=False,
        nav_display_policy="show_when_allowed",
    ),


    DashboardPageDefinition(
        page_id="dashboardguide",
        nav_group="Help & UAT",
        title="Dashboard User Guide / UAT Checklist",
        icon="📘",
        renderer_name="render_dashboard_guidance_page",
        data_contract_key="dashboard_guidance",
        supports_selected_symbol=True,
        supports_empty_state=True,
        export_key="dashboard_guidance_uat_checklist",
        aliases=("dashboard guide", "user guide", "uat checklist", "help", "workflow guide"),
        keywords=(
            "quick start", "daily workflow", "before market", "during market", "after market",
            "status legend", "green amber red", "safe actions", "unsafe actions", "troubleshooting", "glossary", "uat",
        ),
        description=(
            "Read-only professional dashboard user guide and UAT checklist built from registry metadata. "
            "It explains daily workflow, page usage, status colors, safe actions, unsafe actions and troubleshooting without touching trading flows."
        ),
        safety_level="dashboard_guidance_read_only",
        required_roles=("ADMIN", "TRADER", "VIEWER", "DEVELOPER_SUPPORT"),
        visibility_mode="role_aware_optional",
        admin_only=False,
        audit_access_required=False,
        trading_permission_required=False,
        diagnostics_permission_required=False,
        nav_display_policy="show_when_allowed",
    ),



DashboardPageDefinition(
    page_id="productionreadiness",
    nav_group="Help & UAT",
    title="Production Readiness / Freeze Report",
    icon="✅",
    renderer_name="render_production_readiness_page",
    data_contract_key="production_readiness",
    supports_selected_symbol=False,
    supports_empty_state=True,
    export_key="production_readiness_freeze_report",
    aliases=("production readiness", "freeze report", "delivery pack", "final audit", "release readiness"),
    keywords=(
        "release summary", "phase completion", "page inventory", "endpoint inventory", "safety matrix",
        "regression tests", "launch json", "developer flow", "static safety scan", "freeze recommendation",
    ),
    description=(
        "Read-only final production-readiness and freeze report. It inspects registry metadata, page API metadata, "
        "local test inventory, launch hash and static dashboard safety scan without touching trading flows."
    ),
    safety_level="production_readiness_read_only",
    required_roles=("ADMIN", "TRADER", "VIEWER", "DEVELOPER_SUPPORT"),
    visibility_mode="role_aware_optional",
    admin_only=False,
    audit_access_required=False,
    trading_permission_required=False,
    diagnostics_permission_required=False,
    nav_display_policy="show_when_allowed",
),

    DashboardPageDefinition(
        page_id="papermarketvalidation",
        nav_group="REPORTS & EXPORTS",
        title="Paper Market-Day Validation",
        icon="report",
        renderer_name="render_paper_market_day_validation_page",
        data_contract_key="paper_market_day_validation",
        supports_selected_symbol=True,
        supports_empty_state=True,
        export_key="paper_market_day_validation",
        aliases=(
            "paper validation",
            "market day validation",
            "live readiness report",
            "paper proof pack",
            "no trade audit",
            "latency breach audit",
        ),
        keywords=(
            "paper logs",
            "scans count",
            "approved trade count",
            "no trade reasons",
            "missed opportunity",
            "paper pnl",
            "strategy win loss",
            "average r",
            "exit accuracy",
            "latency",
            "time breach",
            "download report",
            "live readiness score",
        ),
        description=(
            "Read-only 5-10 market-day PAPER validation report. It summarizes scans, approvals, "
            "NO_TRADE gates, latency/time breaches, PAPER P&L, exit accuracy and LIVE-readiness "
            "evidence from published logs only."
        ),
        safety_level="reports_read_only",
        required_roles=("ADMIN", "TRADER", "VIEWER", "AUDITOR", "DEVELOPER_SUPPORT"),
        visibility_mode="role_aware_optional",
        audit_access_required=False,
        trading_permission_required=False,
        diagnostics_permission_required=False,
        nav_display_policy="show_when_allowed",
    ),

    DashboardPageDefinition(
        page_id="professionallatency",
        nav_group="REPORTS & EXPORTS",
        title="Professional Latency Architecture",
        icon="latency",
        renderer_name="render_professional_latency_architecture_page",
        data_contract_key="professional_latency_architecture",
        supports_selected_symbol=True,
        supports_empty_state=True,
        export_key="professional_latency_architecture",
        aliases=(
            "professional latency",
            "latency architecture",
            "hot path latency",
            "bulkhead metrics",
            "snapshot consistency",
            "repair queue lag",
        ),
        keywords=(
            "snapshot read",
            "readiness gate",
            "strategy latency",
            "risk gate",
            "publisher lag",
            "repair lag",
            "executor bulkhead",
            "layer consistency",
            "professional architecture",
        ),
        description=(
            "Read-only professional latency architecture report. It summarizes hot/warm/cold path "
            "latency, repair queues, publisher backpressure, executor bulkheads and snapshot consistency "
            "from already-published logs only."
        ),
        safety_level="reports_read_only",
        required_roles=("ADMIN", "TRADER", "VIEWER", "AUDITOR", "DEVELOPER_SUPPORT"),
        visibility_mode="role_aware_optional",
        audit_access_required=False,
        trading_permission_required=False,
        diagnostics_permission_required=False,
        nav_display_policy="show_when_allowed",
    ),

    DashboardPageDefinition(
        page_id="decisiontruth",
        nav_group="Decision & Risk",
        title="Decision Truth Journey",
        icon="🧾",
        renderer_name="render_decision_truth_page",
        data_contract_key="decision_truth_outputs",
        supports_selected_symbol=True,
        supports_empty_state=True,
        export_key="decision_truth_journey",
        aliases=(
            "decision truth",
            "strategy truth",
            "why trade",
            "why no trade",
            "loss attribution",
            "backtest truth",
            "decision latency",
        ),
        keywords=(
            "approval",
            "rejection",
            "wait",
            "expiry",
            "strike",
            "executable pricing",
            "rr",
            "tradability",
            "late entry",
            "exit truth",
            "spread value",
            "proxy backtest",
            "real option premium",
            "loss reason",
            "latency",
        ),
        description=(
            "Read-only page for Phase 1A-1F decision truth outputs: journey, "
            "strategy construction, executable pricing, tradability, exit truth, "
            "backtest mode, loss attribution and latency."
        ),
        safety_level="risk",
        visibility_mode="role_aware_optional",
        audit_access_required=False,
        trading_permission_required=False,
        diagnostics_permission_required=False,
        nav_display_policy="show_when_allowed",
    ),

    DashboardPageDefinition(
        page_id="configgovernance",
        nav_group="Admin & Settings",
        title="Config Governance & Approval",
        icon="🛡️",
        renderer_name="render_config_governance_page",
        data_contract_key="config_governance",
        supports_selected_symbol=False,
        supports_empty_state=True,
        export_key="config_governance_approval",
        aliases=("config governance", "approval workflow", "config approval", "masked diff", "rollback"),
        keywords=("config", "yaml", "approval", "admin", "protected path", "rollback", "masked secret"),
        description="Auth-gated config change request, admin approval, masked diff and rollback workflow foundation.",
        safety_level="admin_config_governance",
        required_roles=("ADMIN", "TRADER", "DEVELOPER_SUPPORT"),
        visibility_mode="session_role_only",
        admin_only=False,
        audit_access_required=False,
        trading_permission_required=False,
        diagnostics_permission_required=False,
        nav_display_policy="show_when_allowed",
    ),

    DashboardPageDefinition(
        page_id="runtimecontrol",
        nav_group="System & Diagnostics",
        title="Runtime Control Panel",
        icon="🧭",
        renderer_name="render_runtime_control_page",
        data_contract_key="runtime_control",
        supports_selected_symbol=False,
        supports_empty_state=True,
        export_key="runtime_control_panel",
        aliases=("runtime control", "runtime status", "shutdown", "session binding", "graceful stop"),
        keywords=("runtime", "auth session", "market scan", "graceful shutdown", "cleanup", "raw main.py", "broker order call"),
        description="Role-aware runtime session binding, graceful shutdown status and runtime safety contract panel.",
        safety_level="runtime_control",
        required_roles=("ADMIN", "TRADER", "DEVELOPER_SUPPORT"),
        visibility_mode="session_role_only",
        admin_only=False,
        audit_access_required=False,
        trading_permission_required=False,
        diagnostics_permission_required=False,
        nav_display_policy="show_when_allowed",
    ),

    DashboardPageDefinition(
        page_id="userrights",
        nav_group="Admin & Settings",
        title="User Management & Role Governance",
        icon="🔐",
        renderer_name="render_user_rights_page",
        data_contract_key="user_rights",
        supports_selected_symbol=False,
        supports_empty_state=True,
        export_key="user_rights_rbac",
        aliases=("user rights", "rbac", "roles", "admin", "permissions"),
        keywords=("login", "logout", "session", "admin", "user management", "role permissions"),
        description="Admin-only user rights and RBAC governance foundation.",
        safety_level="admin_only",
        required_roles=("ADMIN",),
        visibility_mode="session_role_only",
        admin_only=True,
        audit_access_required=True,
        trading_permission_required=False,
        diagnostics_permission_required=False,
        nav_display_policy="admin_only_when_session_available",
    ),
)

_LEGACY_DASHBOARD_PAGE_IDS: tuple[str, ...] = (
    "aishadow",
    "approvalqueue",
    "backtestpro",
    "backtestresults",
    "bestsetup",
    "brokertruth",
    "capital",
    "chart",
    "command",
    "compliancegovernance",
    "context",
    "customscanner",
    "dailyrisk",
    "datareliability",
    "datatruthgate",
    "datebacktest",
    "decision",
    "exitintel",
    "institutionalsafety",
    "learningcontrol",
    "lifecycleintel",
    "livehardening",
    "livemarketscanner",
    "marketmood",
    "missedopportunity",
    "optionmarketmood",
    "optionreplay",
    "performance",
    "positioncontrol",
    "positions",
    "prediction",
    "productionhealth",
    "quantscenario",
    "reports",
    "researchvalidation",
    "risk",
    "scannerlibrary",
    "scannerworkflow",
    "selfgovernance",
    "setupwatch",
    "simpleview",
    "smallcapital",
    "smallcapitalpro",
    "smartexecution",
    "strategydiscovery",
    "strategyfactory",
    "strategypro",
    "strategyranking",
    "strikeinsights",
    "technicalsummary",
    "telegramaction",
    "telegramcontrol",
    "telegramdaily",
    "telegramsnapshots",
    "unifiedtruth",
    "virtualdeployment",
    "volatilityintel",
    "whytrade",
)


_LEGACY_PAGE_TITLES: dict[str, str] = {
    "aishadow": "AI Shadow Analysis",
    "approvalqueue": "Approval Queue",
    "backtestpro": "Backtest Replay Pro",
    "backtestresults": "Backtest Result Table",
    "bestsetup": "Best Setup",
    "brokertruth": "Broker Truth",
    "capital": "Capital Governance",
    "chart": "Live Chart Cockpit",
    "command": "Command Center",
    "compliancegovernance": "Compliance Governance",
    "context": "Market Context",
    "customscanner": "Custom Scanner",
    "dailyrisk": "Daily Risk",
    "datareliability": "Data Reliability",
    "datatruthgate": "Data Truth Gate",
    "datebacktest": "Date Backtest",
    "decision": "Decision Engine",
    "exitintel": "Exit Intelligence",
    "institutionalsafety": "Institutional Live Safety & Edge Validation",
    "learningcontrol": "Learning Control",
    "lifecycleintel": "Lifecycle Intelligence",
    "livehardening": "Live Hardening",
    "livemarketscanner": "Live Market Scanner",
    "marketmood": "Market Mood",
    "missedopportunity": "Missed Opportunity Review",
    "optionmarketmood": "Option Market Mood",
    "optionreplay": "Option Replay",
    "performance": "Performance Analytics",
    "positioncontrol": "Position Control",
    "positions": "Positions",
    "prediction": "Prediction",
    "productionhealth": "Production Health",
    "quantscenario": "Quant Scenario",
    "reports": "Reports",
    "researchvalidation": "Research Validation",
    "risk": "Risk",
    "scannerlibrary": "Scanner Library",
    "scannerworkflow": "Scanner-to-Trade Workflow",
    "selfgovernance": "Self Governance",
    "setupwatch": "Setup Watch",
    "simpleview": "Simple View",
    "smallcapital": "Small Capital",
    "smallcapitalpro": "Small Capital Pro",
    "smartexecution": "Smart Execution",
    "strategydiscovery": "Strategy Discovery",
    "strategyfactory": "Strategy Factory",
    "strategypro": "Strategy Pro",
    "strategyranking": "Strategy Ranking",
    "strikeinsights": "Strike Insights",
    "technicalsummary": "Technical Summary",
    "telegramaction": "Telegram Actionable Execution",
    "telegramcontrol": "Telegram Control",
    "telegramdaily": "Telegram Daily Summary",
    "telegramsnapshots": "Telegram Snapshots",
    "unifiedtruth": "Unified Truth",
    "virtualdeployment": "Virtual Deployment",
    "volatilityintel": "Volatility Intelligence",
    "whytrade": "Why Trade / No Trade",
}


def _legacy_page_title(page_id: str) -> str:
    return _LEGACY_PAGE_TITLES.get(page_id, page_id.replace("_", " ").replace("-", " ").title())


def _legacy_page_definitions(existing_ids: set[str]) -> tuple[DashboardPageDefinition, ...]:
    pages: list[DashboardPageDefinition] = []
    for page_id in _LEGACY_DASHBOARD_PAGE_IDS:
        if page_id in existing_ids:
            continue
        title = _legacy_page_title(page_id)
        pages.append(
            DashboardPageDefinition(
                page_id=page_id,
                nav_group="Legacy Bound Pages",
                title=title,
                icon="page",
                renderer_name="render_legacy_dashboard_page",
                data_contract_key=f"legacy_page__{page_id}",
                supports_selected_symbol=True,
                supports_empty_state=True,
                export_key=f"legacy_page__{page_id}",
                aliases=(title.lower(), page_id),
                keywords=("legacy dashboard page", "page api bound", "read only"),
                description=(
                    "Existing dashboard page bound to the registry-backed page API. "
                    "The browser preserves the legacy layout and disables full-summary fallback."
                ),
                safety_level="legacy_page_api_bound_read_only",
                required_roles=("ADMIN", "TRADER", "VIEWER", "AUDITOR", "DEVELOPER_SUPPORT"),
                visibility_mode="legacy_static_nav",
                nav_display_policy="show_when_allowed",
            )
        )
    return tuple(pages)


_PAGES = _PAGES + _legacy_page_definitions({page.page_id for page in _PAGES})


def validate_page_registry(pages: Iterable[DashboardPageDefinition]) -> tuple[DashboardPageDefinition, ...]:
    """Validate registry integrity and return an immutable tuple.

    Duplicate page IDs or missing renderer functions are treated as developer
    errors because they can break navigation or page rendering silently.
    """

    normalized = tuple(pages)
    seen: set[str] = set()
    duplicates: list[str] = []
    for page in normalized:
        if not page.page_id:
            raise ValueError("Dashboard page registry contains a page without page_id.")
        if page.page_id in seen:
            duplicates.append(page.page_id)
        seen.add(page.page_id)
        if page.renderer_name not in _RENDERERS:
            raise ValueError(
                f"Dashboard page '{page.page_id}' references missing renderer '{page.renderer_name}'."
            )
    if duplicates:
        raise ValueError("Duplicate dashboard page_id values detected: " + ", ".join(sorted(set(duplicates))))
    return normalized


def get_registered_dashboard_pages() -> tuple[DashboardPageDefinition, ...]:
    """Return all page definitions currently migrated to the registry."""

    return validate_page_registry(_PAGES)


def get_page_definition(page_id: str) -> DashboardPageDefinition | None:
    """Return one page definition by page_id, if registered."""

    return next((page for page in get_registered_dashboard_pages() if page.page_id == page_id), None)


def get_navigation_groups() -> dict[str, tuple[DashboardPageDefinition, ...]]:
    """Group registered pages by dashboard navigation group."""

    groups: dict[str, list[DashboardPageDefinition]] = {}
    for page in get_registered_dashboard_pages():
        groups.setdefault(page.nav_group, []).append(page)
    return {group: tuple(items) for group, items in groups.items()}


def get_page_search_index() -> list[dict[str, object]]:
    """Return UI-search metadata without triggering data refresh or trading logic."""

    return [
        {
            "page_id": page.page_id,
            "nav_group": page.nav_group,
            "title": page.title,
            "aliases": list(page.aliases),
            "keywords": list(page.keywords),
            "description": page.description,
            "safety_level": page.safety_level,
            "required_roles": page.required_roles,
            "visibility_mode": page.visibility_mode,
            "admin_only": page.admin_only,
            "audit_access_required": page.audit_access_required,
            "trading_permission_required": page.trading_permission_required,
            "diagnostics_permission_required": page.diagnostics_permission_required,
            "nav_display_policy": page.nav_display_policy,
            "supports_selected_symbol": page.supports_selected_symbol,
            "data_contract_key": page.data_contract_key,
            "export_key": page.export_key,
        }
        for page in get_registered_dashboard_pages()
    ]


def render_dashboard_page(page_id: str, context: dict | None = None) -> str:
    """Render a registry-backed page by id.

    This function is intentionally pure from a trading-system perspective. It
    only calls page renderer functions and does not load broker/data services.

    Institutional navigation safety rule:
    every sidebar/nav page must have a matching ``<section id="page-..."
    class="page">`` container because the legacy dashboard JavaScript opens
    pages by ``showPage(page_id)`` and toggles only elements with ``.page``.
    Some phase renderers returned their own internal section ids (for example
    strategyScenarioPage/backtestReplayTrustPage), which made the nav link keep
    the old active page visible. We wrap those renderers here instead of editing
    each page renderer and risking UI drift.
    """

    page = get_page_definition(page_id)
    if page is None:
        raise KeyError(f"Dashboard page '{page_id}' is not registered.")
    renderer = _RENDERERS[page.renderer_name]
    html = renderer(context)
    marker = f'id="page-{page_id}"'
    if marker in html and 'class="page' in html[html.find(marker): html.find(marker) + 160]:
        return html
    return (
        f'<section id="page-{page_id}" class="page registryPage" '
        f'data-registry-page="{page_id}">' + html + '</section>'
    )


def is_page_visible_for_role(page: DashboardPageDefinition, role: str | DashboardRole | None, session_available: bool = True) -> bool:
    """Return whether a registry-backed page is visible for the supplied role.

    When no session is available, the function intentionally preserves the old
    developer dashboard behavior by returning True for all registered pages.
    Phase 6 makes filtering optional and context-driven; it does not globally
    hide pages from existing developer/debug flows.
    """

    if not session_available:
        return True
    return role_allows_page(
        role,
        required_roles=page.required_roles,
        admin_only=page.admin_only,
        audit_access_required=page.audit_access_required,
        trading_permission_required=page.trading_permission_required,
        diagnostics_permission_required=page.diagnostics_permission_required,
    )


def filter_pages_for_role(role: str | DashboardRole | None, session_available: bool = True) -> tuple[DashboardPageDefinition, ...]:
    """Return registry pages visible for a role without mutating global nav.

    ADMIN sees every registered page. TRADER/VIEWER/DEVELOPER_SUPPORT see only
    pages permitted by metadata. When called without a session, old developer
    flow is preserved and all registered pages are returned.
    """

    pages = get_registered_dashboard_pages()
    if not session_available:
        return pages
    normalized = normalize_role(role)
    if normalized == DashboardRole.ADMIN:
        return pages
    return tuple(page for page in pages if is_page_visible_for_role(page, normalized, session_available=True))


def get_navigation_groups_for_role(role: str | DashboardRole | None, session_available: bool = True) -> dict[str, tuple[DashboardPageDefinition, ...]]:
    groups: dict[str, list[DashboardPageDefinition]] = {}
    for page in filter_pages_for_role(role, session_available=session_available):
        groups.setdefault(page.nav_group, []).append(page)
    return {group: tuple(items) for group, items in groups.items()}


def role_context(role: str | DashboardRole | None = None, session_available: bool = False) -> dict[str, object]:
    """Return lightweight current-role context for optional dashboard auth UX."""

    normalized = normalize_role(role) if session_available else normalize_role("DEVELOPER_SUPPORT")
    return {
        "role_context_available": bool(session_available),
        "developer_flow_preserved": not bool(session_available),
        "role": normalized.value,
        "visible_pages": [page.page_id for page in filter_pages_for_role(normalized, session_available=session_available)],
    }
