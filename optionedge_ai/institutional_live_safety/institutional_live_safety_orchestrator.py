from __future__ import annotations

from typing import Any, Dict, List

from .broker_reconciliation_v2 import BrokerReconciliationV2
from .dashboard_context_controller_v2 import DashboardContextControllerV2
from .data_quality_gate_v2 import PreTradeDataQualityGate
from .loss_prevention_intelligence import LossPreventionIntelligence
from .option_execution_realism import RealisticOptionFillSimulator
from .post_session_learning_review import PostSessionLearningReview
from .strategy_edge_score_engine import StrategyEdgeScoreEngine
from .telegram_advanced_approval import TelegramAdvancedApprovalBuilder
from .order_lifecycle_state_machine import OrderLifecycleStateMachine
from .action_command_gateway import DashboardActionCommandGateway, MuteSetupStore
from .chart_snapshot_renderer import ChartSnapshotRenderer
from .event_risk_calendar import EventRiskCalendar
from .models import first, instrument_of, safe_float, strategy_of


class InstitutionalLiveSafetyOrchestrator:
    """Composes institutional safety, edge validation and action-readiness analyses."""

    def __init__(self, config: Dict[str, Any] | None = None):
        cfg = config or {}
        self.config = cfg
        self.edge = StrategyEdgeScoreEngine(cfg.get("strategy_edge", {}))
        self.data_gate = PreTradeDataQualityGate(cfg.get("data_quality_gate", {}))
        self.recon = BrokerReconciliationV2(cfg.get("broker_reconciliation", {}))
        self.fill = RealisticOptionFillSimulator(cfg.get("option_fill_simulator", {}))
        self.loss = LossPreventionIntelligence(cfg.get("loss_prevention", {}))
        self.telegram = TelegramAdvancedApprovalBuilder(cfg.get("telegram_advanced_approval", {}))
        self.learning = PostSessionLearningReview(cfg.get("learning_review", {}))
        self.context = DashboardContextControllerV2()
        self.order_lifecycle = OrderLifecycleStateMachine(cfg.get("order_lifecycle", {}))
        self.actions = DashboardActionCommandGateway(cfg.get("dashboard_action_state_path", "data/state/dashboard_action_commands.jsonl"))
        self.mute_store = MuteSetupStore(cfg.get("telegram_advanced_approval", {}).get("mute_store_path", "data/state/muted_setups.json"))
        self.snapshots = ChartSnapshotRenderer(cfg.get("chart_snapshot_dir", "data/reports/chart_snapshots"))
        self.event_calendar = EventRiskCalendar(cfg.get("event_risk_calendar", {}))

    def build_dashboard_pages(self, *, symbol: str, start: str, end: str, mode: str | None, data: Dict[str, List[Dict[str, Any]]], trades: List[Dict[str, Any]], closed_trades: List[Dict[str, Any]], decisions: List[Dict[str, Any]], candidates: List[Dict[str, Any]], open_positions: List[Dict[str, Any]], executions: List[Dict[str, Any]], alerts: List[Dict[str, Any]], backtest_reports: List[Dict[str, Any]]) -> Dict[str, Any]:
        sym = (symbol or "NIFTY").upper()
        option_rows = data.get("option_replay_reports", []) + data.get("option_premium_candles", []) + data.get("recent_trade_legs", []) + data.get("trade_legs", [])
        dq = self.data_gate.evaluate(data.get("data_quality_events", []) + data.get("data_reliability", []), option_rows, data.get("websocket_recovery", []), sym)
        recon = self.recon.evaluate(open_positions, data.get("broker_reconciliation", []) + data.get("position_supervisor", []), executions, sym)
        order_lifecycle = self.order_lifecycle.evaluate(executions, data.get("order_events", []) + data.get("live_execution_hardening", []) + data.get("exit_orders", []), open_positions, sym)
        fill = self.fill.evaluate(option_rows, closed_trades + trades, sym)
        loss = self.loss.evaluate(closed_trades + trades, decisions, candidates, sym)
        edges = self.edge.evaluate(closed_trades + trades, candidates, sym)
        regime_matrix = self.edge.regime_matrix(closed_trades + trades, sym)
        latest_decision = self._latest(decisions + candidates)
        candles = data.get("candles", []) + data.get("historical_candles", []) + data.get("chart_events", [])
        snapshot_symbol = sym if sym != "ALL" else (instrument_of(latest_decision) or "NIFTY")
        if bool(self.config.get("render_chart_snapshot_on_dashboard_refresh", False)):
            try:
                chart_snapshot = self.snapshots.render_svg(snapshot_symbol, candles, "Approval context snapshot")
            except Exception as exc:
                chart_snapshot = {
                    "status": "FAILED_NON_BLOCKING",
                    "symbol": snapshot_symbol,
                    "snapshot_path": "",
                    "rows_used": len(list(candles or [])),
                    "reason": f"chart_snapshot_render_failed: {exc}",
                    "read_only_dashboard_refresh": False,
                }
        else:
            chart_snapshot = {
                "status": "SKIPPED_READ_ONLY_DASHBOARD_REFRESH",
                "symbol": snapshot_symbol,
                "snapshot_path": "",
                "rows_used": len(list(candles or [])),
                "reason": "Dashboard summary/API refresh is read-only; chart snapshot file generation is allowed only for explicit alert/detail workflows.",
                "read_only_dashboard_refresh": True,
            }
        telegram = self.telegram.preview(latest_decision, dq, fill, loss, chart_snapshot)
        learning = self.learning.evaluate(decisions, closed_trades + trades, data.get("missed_opportunity", []) + data.get("controlled_learning", []), sym)
        opportunity = self._multi_symbol_opportunity(decisions, candidates)
        no_trade = self._no_trade_intelligence(decisions, candidates, dq, loss)
        expiry = self.event_calendar.evaluate(data.get("manual_events", []) + data.get("external_context_update", []), candidates, sym, start)
        capital = self._capital_growth_plan(data.get("capital_events", []), trades, sym)
        journal = self._trade_journal(closed_trades + trades, decisions, sym)
        portfolio_heat = self._portfolio_heat(open_positions, sym)
        kill = self._kill_switch_state(data.get("kill_switch", []) + data.get("risk_controls", []), recon, loss, order_lifecycle)
        return {
            "dashboard_context_v2": {"summary": [self.context.build(sym, start, end, mode)]},
            "strategy_edge_validation": {"matrix": edges, "summary": self._edge_summary(edges), "regime_matrix": regime_matrix},
            "pre_trade_data_quality_gate": {"summary": [self._strip_checks(dq)], "checks": dq.get("checks", [])},
            "broker_reconciliation_v2": {"summary": [recon.get("summary", {})], "diffs": recon.get("diffs", []), "forced_sync": [self._forced_sync_state(recon, sym)]},
            "order_lifecycle_state_machine": order_lifecycle,
            "realistic_option_execution": {"summary": [self._strip_checks(fill)], "checks": fill.get("checks", []), "simulated_fills": fill.get("simulated_fills", []), "premium_path": [fill.get("premium_path_estimate", {})]},
            "loss_prevention_intelligence": {"summary": [self._strip_checks(loss)], "checks": loss.get("checks", []), "muted_setups": self.mute_store.active(sym)},
            "telegram_advanced_approval": {"preview": [telegram], "actions": [self.telegram.interpret_action("DETAILS", latest_decision)]},
            "post_session_learning_review": {"suggestions": learning.get("suggestions", []), "proposals": learning.get("proposals", []), "summary": [{"symbol": sym, "approval_required": learning.get("require_human_approval"), "live_auto_apply": False}]},
            "no_trade_intelligence": {"summary": [no_trade]},
            "multi_symbol_opportunity_ranking": {"ranking": opportunity},
            "event_expiry_risk": {"summary": [self._strip_events(expiry)], "events": expiry.get("events", [])},
            "capital_growth_planner": {"summary": [capital]},
            "trade_journal_intelligence": {"journal": journal},
            "portfolio_heat_exposure": {"summary": [portfolio_heat]},
            "kill_switch_command_center": {"summary": [kill], "recent_commands": self.actions.recent(20)},
            "chart_snapshot": {"summary": [chart_snapshot]},
        }

    def submit_dashboard_command(self, command: str, symbol: str = "NIFTY", payload: Dict[str, Any] | None = None) -> Dict[str, Any]:
        return self.actions.submit(command, symbol, payload or {})

    def _latest(self, rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        return rows[-1] if rows else {}

    def _strip_checks(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return {k: v for k, v in payload.items() if k not in {"checks", "simulated_fills", "diffs", "premium_path_estimate"}}

    def _strip_events(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return {k: v for k, v in payload.items() if k != "events"}

    def _edge_summary(self, rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        if not rows:
            return [{"status":"WAITING_FOR_EVIDENCE", "action":"Run paper/replay sessions to collect measurable strategy edge."}]
        top = rows[0]
        return [{"best_strategy": top.get("strategy"), "best_symbol": top.get("symbol"), "edge_score": top.get("edge_score"), "recommendation": top.get("recommendation"), "small_capital_suitability": top.get("small_capital_suitability"), "regime_enablement": top.get("regime_enablement")}]

    def _forced_sync_state(self, recon: Dict[str, Any], symbol: str) -> Dict[str, Any]:
        status = recon.get("summary", {}).get("status", "UNKNOWN")
        return {"symbol": symbol, "status": status, "button_label": "Force Broker Sync", "command": "FORCE_BROKER_SYNC", "enabled": True, "reason": recon.get("summary", {}).get("reason") or recon.get("summary", {}).get("action", "Use when broker/internal state differs.")}

    def _no_trade_intelligence(self, decisions, candidates, dq, loss) -> Dict[str, Any]:
        latest = self._latest(list(decisions)[-20:] + list(candidates)[-20:])
        reason = first(latest.get("primary_reject_reason"), latest.get("human_explanation"), latest.get("reason"), default="No active no-trade condition detected.")
        blockers = []
        if dq.get("overall_status") == "BLOCK": blockers.append("DATA_QUALITY")
        if loss.get("status") == "BLOCK": blockers.append("LOSS_PREVENTION")
        if any(x in str(reason).upper() for x in ("LATE", "PREMIUM", "CHOP", "NOISY", "VWAP", "CONFLICT")):
            blockers.append("MARKET_CONDITION")
        decision = "NO_TRADE" if blockers else "WAIT_FOR_HIGH_QUALITY_SETUP"
        return {"decision": decision, "reason": reason, "blockers": ", ".join(blockers) if blockers else "None", "action": "Wait; do not force trade." if blockers else "Continue scanning."}

    def _multi_symbol_opportunity(self, decisions, candidates) -> List[Dict[str, Any]]:
        buckets = {}
        for row in list(decisions)[-100:] + list(candidates)[-150:]:
            inst = instrument_of(row) or "UNKNOWN"
            score = safe_float(first(row.get("trade_quality_score"), row.get("score"), row.get("final_score"), default=0.0))
            if inst not in buckets or score > buckets[inst].get("score", 0):
                buckets[inst] = {"symbol": inst, "score": round(score,2), "strategy": strategy_of(row), "reason": first(row.get("human_explanation"), row.get("primary_reject_reason"), default="Latest candidate"), "action": "WATCH" if score < 75 else "PRIORITIZE"}
        return sorted(buckets.values(), key=lambda x: x.get("score",0), reverse=True) or [{"symbol":"NIFTY/BANKNIFTY", "score":0, "strategy":"WAIT", "reason":"No opportunity records yet.", "action":"RUN_SCANNER"}]

    def _capital_growth_plan(self, capital_events, trades, symbol) -> Dict[str, Any]:
        latest = self._latest(list(capital_events))
        capital = safe_float(first(latest.get("available_capital"), latest.get("configured_capital"), latest.get("capital"), default=50000.0), 50000.0)
        return {"symbol": symbol, "current_capital": capital, "max_risk_per_trade": round(capital * 0.01, 2), "daily_max_loss": round(capital*0.02,2), "weekly_target": round(capital * 0.03, 2), "scale_rule": "Increase size only after 10 stable profitable sessions and edge score PASS."}

    def _trade_journal(self, trades, decisions, symbol) -> List[Dict[str, Any]]:
        out = []
        for t in list(trades)[-20:]:
            if symbol != "ALL" and instrument_of(t) and instrument_of(t) != symbol:
                continue
            out.append({"trade_id": first(t.get("trade_id"), default=""), "instrument": instrument_of(t), "strategy": strategy_of(t), "pnl": first(t.get("net_pnl"), t.get("pnl"), default=0), "review": "Review entry timing, option responsiveness, SL logic and exit quality.", "mistake_type": first(t.get("loss_reasons"), t.get("mistake_type"), default="Not classified yet"), "user_action_required": "Read trade drawer; avoid repeating loss pattern."})
        return out or [{"status":"No trade journal entries yet.", "action":"Complete paper/live trades to generate journal intelligence."}]

    def _portfolio_heat(self, open_positions, symbol) -> Dict[str, Any]:
        rows = list(open_positions)
        risk = sum(abs(safe_float(first(r.get("max_loss"), r.get("risk"), r.get("unrealized_pnl"), default=0.0))) for r in rows)
        same_symbol = [r for r in rows if instrument_of(r) == symbol]
        return {"symbol": symbol, "open_positions": len(rows), "selected_symbol_positions": len(same_symbol), "estimated_open_risk": round(risk,2), "exposure_status": "BLOCK_NEW_TRADE" if len(rows) >= 2 else "OK", "action": "Avoid adding correlated exposure if existing position uses risk budget."}

    def _kill_switch_state(self, controls, recon, loss, order_lifecycle) -> Dict[str, Any]:
        text = " ".join(str(x) for x in list(controls)[-50:]).upper()
        active = any(x in text for x in ("KILL", "PAUSE", "SQUAREOFF", "EMERGENCY")) or loss.get("status") == "BLOCK" or recon.get("summary",{}).get("status") == "BLOCK" or order_lifecycle.get("summary",{}).get("status") == "BLOCK"
        return {"status": "ACTIVE_OR_REQUIRED" if active else "READY", "pause_new_trades": active, "cancel_pending_approvals": active, "force_broker_sync": recon.get("summary",{}).get("status") == "BLOCK", "squareoff_required": "MANUAL_CONFIRMATION_REQUIRED", "switch_to_paper_available": True, "commands": "PAUSE_NEW_TRADES | CANCEL_PENDING_APPROVALS | SQUARE_OFF_REQUEST | SWITCH_TO_PAPER | FORCE_BROKER_SYNC"}
