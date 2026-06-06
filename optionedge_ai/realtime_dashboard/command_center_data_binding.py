"""Command Center data binding adapter for v11_28_147_3.

Pure, read-only dashboard transformation layer.

This module never calls broker/Kite/execution code, never writes files and never
fabricates market values. It only maps already-published dashboard summary data
into Command Center sections so the Trading War Room can render real records
when legacy ``command_center.*`` arrays are empty.
"""
from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict, Iterable, List, Mapping, MutableMapping

CommandCenterPayload = Dict[str, Any]
SummaryPayload = Dict[str, Any]

_COMMAND_CENTER_ARRAYS = (
    "scanner_latest",
    "indicator_latest",
    "fusion_latest",
    "risk_latest",
    "observability_latest",
    "open_positions",
)


class CommandCenterDataBindingAdapter:
    """Populate Command Center sections from real summary/truth rows.

    The adapter is intentionally independent from the dashboard server and data
    service. It accepts a summary payload and returns a new payload, preserving
    all existing top-level fields. No source row is mutated.
    """

    def enrich_summary(self, payload: Mapping[str, Any]) -> SummaryPayload:
        out: SummaryPayload = deepcopy(dict(payload or {}))
        command_center = dict(out.get("command_center") or {})
        command_center.setdefault(
            "description",
            "AI-powered NIFTY/BANKNIFTY options command center for live market intelligence, risk-controlled decisions, and execution-ready trading operations.",
        )

        tables = dict(out.get("tables") or {})
        charts = dict(out.get("charts") or {})
        truth_consistency = dict(out.get("dashboard_truth_consistency") or {})
        recent_decisions = self._rows(tables.get("recent_decisions"))
        truth_rows = self._rows(truth_consistency.get("truth_rows"))
        risk_counts = self._rows(charts.get("risk_control_counts"))
        scanner_scores = self._rows(charts.get("scanner_opportunity_scores"))
        confidence = self._rows(charts.get("decision_confidence_timeline"))
        trade_quality = self._rows(charts.get("trade_quality_scores"))
        instrument_tabs = self._rows(charts.get("instrument_tabs"))
        system_status = dict(out.get("system_status") or {})
        ticker = dict(out.get("selected_market_ticker") or {})

        fallback_sources: List[str] = []
        if recent_decisions:
            fallback_sources.append("tables.recent_decisions")
        if truth_rows:
            fallback_sources.append("dashboard_truth_consistency.truth_rows")
        if scanner_scores:
            fallback_sources.append("charts.scanner_opportunity_scores")
        if confidence:
            fallback_sources.append("charts.decision_confidence_timeline")
        if risk_counts:
            fallback_sources.append("charts.risk_control_counts")
        if trade_quality:
            fallback_sources.append("charts.trade_quality_scores")
        if instrument_tabs:
            fallback_sources.append("charts.instrument_tabs")

        if not self._rows(command_center.get("scanner_latest")):
            command_center["scanner_latest"] = self.build_scanner_latest_from_recent_decisions(
                recent_decisions, scanner_scores, confidence
            )
        if not self._rows(command_center.get("fusion_latest")):
            command_center["fusion_latest"] = self.build_fusion_latest_from_truth_rows(recent_decisions, truth_rows)
        if not self._rows(command_center.get("risk_latest")):
            command_center["risk_latest"] = self.build_risk_latest_from_risk_counts_and_decisions(
                risk_counts, recent_decisions, system_status
            )
        if not self._rows(command_center.get("observability_latest")):
            command_center["observability_latest"] = self.build_observability_latest_from_scan_health_truth(
                recent_decisions, truth_rows, out.get("dashboard_visibility_health") or {}
            )
        if not self._rows(command_center.get("indicator_latest")):
            command_center["indicator_latest"] = self.build_indicator_latest_from_real_sources(
                recent_decisions, scanner_scores, confidence, trade_quality
            )
        if not self._rows(command_center.get("open_positions")):
            command_center.setdefault("open_position_status", "NO_OPEN_POSITIONS")

        command_center["next_actions"] = self.build_next_action_from_rejection_reason(recent_decisions, truth_rows)
        command_center["market_context"] = self.build_market_context(system_status, ticker, recent_decisions)
        command_center["binding_status"] = self.binding_status(command_center, fallback_sources)
        command_center["fallback_sources_used"] = fallback_sources
        command_center["data_binding_version"] = "v11_28_147_3"
        out["command_center"] = command_center
        out["dashboard_render_health"] = self.render_health(out)
        return out

    def render_health(self, payload: Mapping[str, Any], selected_page_alias: str = "tradingwarroom") -> Dict[str, Any]:
        command_center = dict(payload.get("command_center") or {})
        visibility = dict(payload.get("dashboard_visibility_health") or {})
        empty_arrays = [name for name in _COMMAND_CENTER_ARRAYS if name != "open_positions" and not self._rows(command_center.get(name))]
        fallback_sources = list(command_center.get("fallback_sources_used") or [])
        total_rows = int(float(visibility.get("total_rows_loaded") or 0)) if str(visibility.get("total_rows_loaded") or "").replace(".", "", 1).isdigit() else 0
        populated = not empty_arrays
        return {
            "status": "OK" if populated or total_rows > 0 else "NO_DATA",
            "summary_api_ok": True,
            "visibility_health_status": visibility.get("status", "NOT_AVAILABLE"),
            "total_rows_loaded": total_rows,
            "command_center_arrays_populated": populated,
            "command_center_empty_arrays": empty_arrays,
            "frontend_expected_sections": [
                "warRoomMarketContext",
                "warRoomOptionChainMini",
                "warRoomRegimeVol",
                "warRoomDecisionTimeline",
                "warRoomStrategyConstruction",
                "warRoomExecutablePricing",
                "warRoomRiskStatus",
                "warRoomNextAction",
            ],
            "fallback_sources_available": fallback_sources,
            "selected_page_alias": selected_page_alias,
            "resolved_page_id": self.resolve_page_alias(selected_page_alias),
            "render_risk": "LOW" if (populated or fallback_sources) else ("MEDIUM" if total_rows > 0 else "HIGH"),
            "recommended_action": "Dashboard should render Command Center sections." if (populated or fallback_sources) else "Run PAPER scan or inspect missing dashboard sources.",
        }

    @staticmethod
    def resolve_page_alias(alias: str) -> str:
        key = "".join(ch for ch in str(alias or "").lower() if ch.isalnum())
        aliases = {
            "tradingwarroom": "tradingwarroom",
            "tradingwarroompage": "tradingwarroom",
            "tradingwar": "tradingwarroom",
            "warroom": "tradingwarroom",
            "command": "tradingwarroom",
            "commandcenter": "tradingwarroom",
            "optionscommandcenter": "tradingwarroom",
            "dashboard": "tradingwarroom",
            "home": "tradingwarroom",
        }
        return aliases.get(key, "tradingwarroom")

    def build_scanner_latest_from_recent_decisions(
        self,
        decisions: Iterable[Mapping[str, Any]],
        scanner_scores: Iterable[Mapping[str, Any]],
        confidence_rows: Iterable[Mapping[str, Any]],
    ) -> List[Dict[str, Any]]:
        score_by_symbol = self._latest_metric_by_symbol(scanner_scores)
        confidence_by_symbol = self._latest_metric_by_symbol(confidence_rows)
        rows: List[Dict[str, Any]] = []
        for row in self._latest_by_symbol(decisions):
            symbol = self._symbol(row)
            rows.append(
                {
                    "symbol": symbol,
                    "instrument": symbol,
                    "scan_status": self._first(row, "scan_health_truth.sla_status", "scan_health_status", "sla_status", default="NOT_AVAILABLE"),
                    "opportunity_score": score_by_symbol.get(symbol, {}).get("value", self._first(row, "final_score", "chart_score", default="NOT_AVAILABLE")),
                    "decision_confidence": confidence_by_symbol.get(symbol, {}).get("value", self._first(row, "final_score", default="NOT_AVAILABLE")),
                    "latest_decision_status": self._first(row, "status", "decision_status", "final_action", default="NOT_AVAILABLE"),
                    "latest_rejection_reason": self._first(row, "primary_reject_reason", "decision_reason", "reason", default="NOT_AVAILABLE"),
                    "timestamp": self._first(row, "timestamp", "logged_at", default=""),
                    "scan_health": self._first(row, "scan_health_truth.sla_status", "scan_health_status", default="NOT_AVAILABLE"),
                    "source": "tables.recent_decisions",
                }
            )
        return rows[:25]

    def build_fusion_latest_from_truth_rows(
        self,
        decisions: Iterable[Mapping[str, Any]],
        truth_rows: Iterable[Mapping[str, Any]],
    ) -> List[Dict[str, Any]]:
        source_rows = self._latest_by_symbol(list(decisions) or list(truth_rows))
        out: List[Dict[str, Any]] = []
        for row in source_rows:
            symbol = self._symbol(row)
            strategy = self._first(row, "selected_strategy_display", "selected_strategy", default="Blocked before strategy selection")
            out.append(
                {
                    "symbol": symbol,
                    "decision_status": self._first(row, "status", "decision_status", "final_action", default="NOT_AVAILABLE"),
                    "selected_strategy": strategy or "Blocked before strategy selection",
                    "final_score": self._first(row, "final_score", "decision_confidence", default="NOT_AVAILABLE"),
                    "chart_direction": self._first(row, "chart_direction", default="NOT_AVAILABLE"),
                    "regime": self._first(row, "regime", default="NOT_AVAILABLE"),
                    "rejection_stage": self._first(row, "rejection_stage", default="NOT_AVAILABLE"),
                    "primary_reject_reason": self._first(row, "primary_reject_reason", "decision_reason", default="NOT_AVAILABLE"),
                    "timestamp": self._first(row, "timestamp", "created_at", default=""),
                    "source": "tables.recent_decisions" if decisions else "dashboard_truth_consistency.truth_rows",
                }
            )
        return out[:25]

    def build_risk_latest_from_risk_counts_and_decisions(
        self,
        risk_counts: Iterable[Mapping[str, Any]],
        decisions: Iterable[Mapping[str, Any]],
        system_status: Mapping[str, Any],
    ) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        for row in self._latest_by_symbol(decisions):
            reason = self._first(row, "primary_reject_reason", "decision_reason", default="NOT_AVAILABLE")
            rows.append(
                {
                    "symbol": self._symbol(row),
                    "risk_status": self._first(row, "risk_evaluation_status", "capital_truth_status", default="NOT_AVAILABLE"),
                    "rejection_reason": reason,
                    "risk_control_category": self._risk_category(reason),
                    "trade_eligibility": "BLOCKED" if str(reason).upper() not in {"", "NOT_AVAILABLE"} else "NOT_AVAILABLE",
                    "capital_status": self._first(row, "capital_truth_status", "capital_available_display", default="NOT_AVAILABLE"),
                    "kill_switch_status": system_status.get("kill_switch", "NOT_AVAILABLE"),
                    "safety_status": self._first(row, "scan_health_truth.decision_health_envelope.safety_status", default="NOT_AVAILABLE"),
                    "source": "tables.recent_decisions",
                }
            )
        for item in self._rows(risk_counts)[:10]:
            rows.append(
                {
                    "symbol": self._first(item, "name", default="GLOBAL"),
                    "risk_status": "COUNT",
                    "rejection_reason": self._first(item, "name", default="NOT_AVAILABLE"),
                    "risk_control_category": self._risk_category(self._first(item, "name", default="")),
                    "trade_eligibility": "REVIEW",
                    "capital_status": "NOT_AVAILABLE",
                    "kill_switch_status": system_status.get("kill_switch", "NOT_AVAILABLE"),
                    "safety_status": "NOT_AVAILABLE",
                    "count": item.get("value"),
                    "source": "charts.risk_control_counts",
                }
            )
        return rows[:25]

    def build_observability_latest_from_scan_health_truth(
        self,
        decisions: Iterable[Mapping[str, Any]],
        truth_rows: Iterable[Mapping[str, Any]],
        visibility_health: Mapping[str, Any],
    ) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        for row in self._latest_by_symbol(list(decisions) or list(truth_rows)):
            rows.append(
                {
                    "symbol": self._symbol(row),
                    "scan_health_status": self._first(row, "scan_health_truth.sla_status", "scan_health_status", default="NOT_AVAILABLE"),
                    "watchdog_triggered": self._first(row, "scan_health_truth.watchdog_triggered", "watchdog_triggered", default="NOT_AVAILABLE"),
                    "timeout_root_cause": self._first(row, "scan_health_truth.timeout_root_cause", "timeout_root_cause", default="NOT_AVAILABLE"),
                    "true_longest_stage": self._first(row, "scan_health_truth.true_longest_stage", "true_longest_stage", default="NOT_AVAILABLE"),
                    "data_truth_status": self._first(row, "decision_truth.data_truth_status", "data_truth_status", default="NOT_AVAILABLE"),
                    "post_decision_worker_status": self._first(row, "post_decision_event_status", default="NOT_AVAILABLE"),
                    "visibility_health_status": visibility_health.get("status", "NOT_AVAILABLE"),
                    "freshness_latency_status": self._first(row, "latency_status", "freshness_status", default="NOT_AVAILABLE"),
                    "source": "scan_health_truth fields",
                }
            )
        if not rows and visibility_health:
            rows.append(
                {
                    "symbol": "ALL",
                    "scan_health_status": "NOT_AVAILABLE",
                    "watchdog_triggered": "NOT_AVAILABLE",
                    "timeout_root_cause": "NOT_AVAILABLE",
                    "true_longest_stage": "NOT_AVAILABLE",
                    "data_truth_status": "NOT_AVAILABLE",
                    "post_decision_worker_status": "NOT_AVAILABLE",
                    "visibility_health_status": visibility_health.get("status", "NOT_AVAILABLE"),
                    "freshness_latency_status": "NOT_AVAILABLE",
                    "source": "dashboard_visibility_health",
                }
            )
        return rows[:25]

    def build_indicator_latest_from_real_sources(
        self,
        decisions: Iterable[Mapping[str, Any]],
        scanner_scores: Iterable[Mapping[str, Any]],
        confidence_rows: Iterable[Mapping[str, Any]],
        quality_rows: Iterable[Mapping[str, Any]],
    ) -> List[Dict[str, Any]]:
        quality_by_symbol = self._latest_metric_by_symbol(quality_rows)
        out = []
        for row in self.build_scanner_latest_from_recent_decisions(decisions, scanner_scores, confidence_rows):
            symbol = str(row.get("symbol") or "UNKNOWN").upper()
            out.append(
                {
                    "symbol": symbol,
                    "indicator": "decision_quality_context",
                    "score": quality_by_symbol.get(symbol, {}).get("value", row.get("decision_confidence", "NOT_AVAILABLE")),
                    "direction": row.get("latest_decision_status", "NOT_AVAILABLE"),
                    "reason": row.get("latest_rejection_reason", "NOT_AVAILABLE"),
                    "timestamp": row.get("timestamp", ""),
                    "source": "real decision/scanner summary",
                }
            )
        return out[:25]

    def build_next_action_from_rejection_reason(
        self,
        decisions: Iterable[Mapping[str, Any]],
        truth_rows: Iterable[Mapping[str, Any]],
    ) -> List[Dict[str, Any]]:
        rows = self._latest_by_symbol(list(decisions) or list(truth_rows))
        return [
            {
                "symbol": self._symbol(row),
                "reason": self._first(row, "primary_reject_reason", "decision_reason", default="NOT_AVAILABLE"),
                "next_action": self._next_action(self._first(row, "primary_reject_reason", "decision_reason", default="")),
                "rejection_stage": self._first(row, "rejection_stage", default="NOT_AVAILABLE"),
                "timestamp": self._first(row, "timestamp", "created_at", default=""),
                "source": "recent decision reason mapping",
            }
            for row in rows[:10]
        ]

    def build_market_context(
        self,
        system_status: Mapping[str, Any],
        ticker: Mapping[str, Any],
        decisions: Iterable[Mapping[str, Any]],
    ) -> List[Dict[str, Any]]:
        latest = self._rows(decisions)[-1] if self._rows(decisions) else {}
        return [
            {
                "selected_symbol": ticker.get("instrument") or self._symbol(latest),
                "market_session": system_status.get("market_session", "NOT_AVAILABLE"),
                "latest_scan_timestamp": self._first(latest, "timestamp", "logged_at", default=""),
                "latest_decision_status": self._first(latest, "status", "decision_status", default="NOT_AVAILABLE"),
                "primary_reject_reason": self._first(latest, "primary_reject_reason", "decision_reason", default="NOT_AVAILABLE"),
                "ticker_status": ticker.get("source", "NOT_AVAILABLE"),
                "last_price": ticker.get("last_price", "—"),
                "system_health": system_status.get("health", "NOT_AVAILABLE"),
                "source": "system_status + selected_market_ticker + recent_decisions",
            }
        ]

    @staticmethod
    def binding_status(command_center: Mapping[str, Any], fallback_sources: List[str]) -> Dict[str, Any]:
        empty_arrays = [name for name in _COMMAND_CENTER_ARRAYS if name != "open_positions" and not CommandCenterDataBindingAdapter._rows(command_center.get(name))]
        return {
            "status": "POPULATED" if not empty_arrays else "PARTIAL",
            "empty_arrays": empty_arrays,
            "fallback_sources_used": list(fallback_sources),
            "blank_dashboard_risk": "LOW" if not empty_arrays or fallback_sources else "HIGH",
        }

    @staticmethod
    def _rows(value: Any) -> List[Dict[str, Any]]:
        if isinstance(value, list):
            return [dict(v) for v in value if isinstance(v, Mapping)]
        return []

    @staticmethod
    def _first(row: Mapping[str, Any], *keys: str, default: Any = "") -> Any:
        for key in keys:
            if key in row and row.get(key) not in (None, ""):
                return row.get(key)
        return default

    def _symbol(self, row: Mapping[str, Any]) -> str:
        return str(self._first(row, "instrument", "symbol", "name", default="UNKNOWN") or "UNKNOWN").upper()

    def _latest_by_symbol(self, rows: Iterable[Mapping[str, Any]]) -> List[Dict[str, Any]]:
        latest: MutableMapping[str, Dict[str, Any]] = {}
        for row in self._rows(list(rows)):
            sym = self._symbol(row)
            latest[sym] = dict(row)
        return list(latest.values())

    def _latest_metric_by_symbol(self, rows: Iterable[Mapping[str, Any]]) -> Dict[str, Dict[str, Any]]:
        out: Dict[str, Dict[str, Any]] = {}
        for row in self._rows(list(rows)):
            sym = str(self._first(row, "name", "instrument", "symbol", default="UNKNOWN") or "UNKNOWN").upper()
            out[sym] = dict(row)
        return out

    @staticmethod
    def _risk_category(reason: Any) -> str:
        text = str(reason or "").upper()
        if "SCAN_TIMEOUT" in text:
            return "SCAN_TIMEOUT"
        if "CHOP" in text:
            return "MARKET_QUALITY"
        if "NO_APPROVED" in text or "STRATEGY" in text:
            return "STRATEGY_SELECTION"
        if "DATA" in text or "QUOTE" in text:
            return "DATA_TRUTH"
        return "GENERAL_RISK"

    @staticmethod
    def _next_action(reason: Any) -> str:
        text = str(reason or "").upper()
        if "SCAN_TIMEOUT" in text:
            return "Fix scan hot-path latency before considering trades."
        if "CHOP_QUALITY_BLOCK" in text or "CHOP" in text:
            return "Wait for clean regime and avoid chop-driven entries."
        if "NO_APPROVED_EXECUTABLE_STRATEGY" in text or "NO_APPROVED" in text:
            return "Wait for better executable spread/strategy approval."
        if "DATA" in text or "QUOTE" in text:
            return "Fix data truth before execution."
        if not text or text == "NOT_AVAILABLE":
            return "No actionable decision reason published yet."
        return "No trade — conditions not approved."
