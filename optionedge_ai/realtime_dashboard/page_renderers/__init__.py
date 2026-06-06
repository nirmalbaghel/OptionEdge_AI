"""Modular dashboard page renderers.

Phase 3 introduces this package as an additive, backward-compatible
foundation. Existing monolithic dashboard rendering remains available while
selected pages can move into page-specific renderers safely.
"""

from .decision_truth_page import render_decision_truth_page

__all__ = ["render_decision_truth_page"]

from .position_risk_page import render_position_risk_page
__all__.append("render_position_risk_page")

from .option_chain_pro_page import render_option_chain_pro_page

from .strategy_scenario_page import render_strategy_scenario_page
__all__.append("render_strategy_scenario_page")

from .backtest_replay_trust_page import render_backtest_replay_trust_page
__all__.append("render_backtest_replay_trust_page")

from .trade_review_journal_page import render_trade_review_journal_page
__all__.append("render_trade_review_journal_page")

from .alert_center_page import render_alert_center_page
__all__.append("render_alert_center_page")

from .dashboard_guidance_page import render_dashboard_guidance_page
__all__.append("render_dashboard_guidance_page")

from .production_readiness_page import render_production_readiness_page

from .zone_oi_flow_page import render_zone_oi_flow_page
