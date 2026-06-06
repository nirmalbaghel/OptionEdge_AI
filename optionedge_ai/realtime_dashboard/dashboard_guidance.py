"""Dashboard User Guide / UAT Checklist data contract.

Phase 21 read-only dashboard guidance and UAT workflow polish. This module
builds professional English guidance from page registry metadata and safe page
contract names only. It never calls broker/Kite/Telegram/order APIs, never sends
Telegram messages, never fetches historical data, and never recomputes live
trading decisions.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable

SAFETY_CONTRACT = {
    "read_registry_metadata_only": True,
    "broker_kite_call": False,
    "telegram_api_call": False,
    "telegram_send_from_dashboard": False,
    "order_api_call": False,
    "historical_fetch_from_dashboard": False,
    "decision_recompute_from_dashboard": False,
    "fake_dummy_values": False,
}

PRIMARY_PAGE_GUIDANCE = {
    "commandcockpit": {
        "what_it_means": "Primary action-first view for the trading day. Start here to understand final state, why, next action, data truth, broker truth, runtime, risk, position and alert status.",
        "when_to_open": "Open first after starting the dashboard and keep it as the main daily control page.",
        "safe_use": "Use it as a navigation hub and status summary. Drill down into specialized pages before taking manual action.",
        "unsafe_use": "Do not treat the cockpit alone as proof of execution or broker truth. Verify Execution Truth and Position Risk for open trades.",
    },
    "decisiontruth": {
        "what_it_means": "Explains the decision journey: approval, rejection, wait state, strategy construction, pricing truth, late-entry checks, and loss/backtest attribution.",
        "when_to_open": "Open whenever the system says WAIT, NO_TRADE, UNSAFE, or a trade is unexpectedly rejected.",
        "safe_use": "Use rejection and wait reasons to understand what condition must improve before a trade can be considered.",
        "unsafe_use": "Do not override a rejection manually unless data truth, risk, and broker truth have been verified separately.",
    },
    "optionchainpro": {
        "what_it_means": "Professional read-only option-chain view with CE/PE ladder, OI, IV, Greeks, bid/ask, liquidity, freshness and tradeability warnings.",
        "when_to_open": "Open before approving or reviewing any options strategy to verify option-chain quality and liquidity.",
        "safe_use": "Use stale quote, wide spread, low depth and partial-data warnings as blockers for manual confidence.",
        "unsafe_use": "Do not assume a strike is tradable when bid/ask, depth or freshness is missing.",
    },
    "strategyscenario": {
        "what_it_means": "Shows payoff, max profit/loss, breakeven, scenario matrix, IV shifts and theta impact from published strategy legs only.",
        "when_to_open": "Open before reviewing strategy risk or after a trade to understand scenario exposure.",
        "safe_use": "Use unavailable states honestly; missing leg data means payoff cannot be trusted.",
        "unsafe_use": "Do not invent payoff from incomplete legs or use unsupported strategy structures as exact risk truth.",
    },
    "executiontruth": {
        "what_it_means": "Consolidated execution/order blotter for planned/submitted/acknowledged/filled/rejected/cancelled orders, protection, slippage and broker sync.",
        "when_to_open": "Open immediately after any trade entry/exit or whenever alerts mention execution, protection or broker mismatch.",
        "safe_use": "Use this as proof of execution safety before trusting P&L or position risk.",
        "unsafe_use": "Do not treat open position P&L as reliable if fill verification, protection or broker sync is unsafe.",
    },
    "positionrisk": {
        "what_it_means": "Open-position risk view with spread value, unrealized/booked P&L separation, Greeks, theta/IV risk, protection and exit trigger status.",
        "when_to_open": "Open whenever a position is active or when the cockpit says EXIT, UNSAFE, TARGET_NEAR, SL_NEAR or HOLD.",
        "safe_use": "Use it to confirm whether current risk is protected, unprotected, collapsing, near SL, near target, or closed.",
        "unsafe_use": "Do not ignore protection missing, fill unverified, or spread collapse warnings.",
    },
    "backtestreplaytrust": {
        "what_it_means": "Replay trust page showing whether a replay used real option premium, partial option premium, index proxy or missing data.",
        "when_to_open": "Open while reviewing a backtest or replay result before accepting P&L/trade quality conclusions.",
        "safe_use": "Trust real option premium with good coverage more than index-proxy or partial-data replay.",
        "unsafe_use": "Do not compare strategy performance using fake or incomplete option premium rows.",
    },
    "tradereviewjournal": {
        "what_it_means": "Post-trade journal for booked vs unrealized P&L, loss reason, improvement action, execution issue, premium decay, IV crush and replay reference.",
        "when_to_open": "Open after market close or after any losing/unusual trade.",
        "safe_use": "Use it to find repeatable root causes and convert them into future blocking or improvement rules.",
        "unsafe_use": "Do not tune strategy thresholds from one trade without replay/data-quality confirmation.",
    },
    "productionreadiness": {
        "purpose": "Final production-readiness, safety, regression and freeze report.",
        "when_to_open": "Open before final delivery, after regression or before promoting a release pack.",
        "safe_use": "Verify page inventory, endpoint inventory, launch hash, static scan and known limitations.",
        "unsafe_use": "Do not treat static readiness as real market-day/live broker validation.",
        "status_to_watch": "Freeze recommendation, readiness score, static scan, launch profile status",
    },
    "alertcenter": {
        "what_it_means": "Alert/siren/notification intelligence page showing critical alerts, siren eligibility, Telegram policy and suppressed diagnostics.",
        "when_to_open": "Open when a siren/popup appears or when you want to check whether an alert was suppressed, muted, snoozed or acknowledged.",
        "safe_use": "Use critical siren rows as immediate investigation triggers.",
        "unsafe_use": "Do not use routine diagnostics as trading evidence.",
    },
    "runtimecontrol": {
        "what_it_means": "Runtime status and graceful shutdown control for authenticated dashboard sessions.",
        "when_to_open": "Open when market scan/runtime status is unclear or a controlled shutdown is required.",
        "safe_use": "Use graceful stop/status only within allowed role permissions.",
        "unsafe_use": "Do not use dashboard controls to bypass broker/risk/order safety.",
    },
    "configgovernance": {
        "what_it_means": "Admin-governed config change workflow with protected paths, masked diffs, approval, backup and rollback.",
        "when_to_open": "Open when changing broker, Telegram, risk, execution, capital, live-trading or dashboard auth config.",
        "safe_use": "Use approval flow and masked diffs for sensitive/live-risk settings.",
        "unsafe_use": "Do not store plaintext secrets or apply protected changes outside governance when enabled.",
    },
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _page_link(page_id: str, title: str | None = None) -> dict[str, str]:
    return {"page_id": page_id, "title": title or page_id, "anchor": f"#{page_id}"}


@dataclass(frozen=True)
class GuidanceStep:
    step: int | str
    title: str
    description: str
    expected_status: str = ""
    next_action: str = ""
    drilldown_page_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PageGuidanceRow:
    page_id: str
    title: str
    nav_group: str
    purpose: str
    when_to_open: str
    safe_use: str
    unsafe_use: str
    status_to_watch: str
    drilldown_anchor: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class UatChecklistRow:
    section: str
    check: str
    expected_evidence: str
    pass_condition: str
    fail_action: str
    page_id: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class DashboardGuidanceDataContract:
    selected_symbol: str = "ALL"
    mode: str = "ALL"
    user_role: str = "VIEWER"
    quick_start_steps: list[dict[str, Any]] = field(default_factory=list)
    daily_workflow_steps: list[dict[str, Any]] = field(default_factory=list)
    page_guidance_rows: list[dict[str, Any]] = field(default_factory=list)
    status_legend_rows: list[dict[str, Any]] = field(default_factory=list)
    safe_action_rows: list[dict[str, Any]] = field(default_factory=list)
    unsafe_action_rows: list[dict[str, Any]] = field(default_factory=list)
    uat_checklist_rows: list[dict[str, Any]] = field(default_factory=list)
    troubleshooting_rows: list[dict[str, Any]] = field(default_factory=list)
    glossary_rows: list[dict[str, Any]] = field(default_factory=list)
    drilldown_links: list[dict[str, str]] = field(default_factory=list)
    safety_contract: dict[str, Any] = field(default_factory=lambda: dict(SAFETY_CONTRACT))
    generated_at: str = field(default_factory=_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class DashboardGuidanceBuilder:
    """Build dashboard user guidance from registry metadata only."""

    def __init__(self, pages: Iterable[Any] | None = None) -> None:
        if pages is None:
            from optionedge_ai.realtime_dashboard.page_registry import get_registered_dashboard_pages
            pages = get_registered_dashboard_pages()
        self.pages = list(pages or [])
        self.page_by_id = {p.page_id: p for p in self.pages}

    def build(self, selected_symbol: str = "ALL", mode: str = "ALL", user_role: str = "VIEWER") -> DashboardGuidanceDataContract:
        return DashboardGuidanceDataContract(
            selected_symbol=selected_symbol or "ALL",
            mode=mode or "ALL",
            user_role=user_role or "VIEWER",
            quick_start_steps=[s.to_dict() for s in self._quick_start_steps()],
            daily_workflow_steps=[s.to_dict() for s in self._daily_workflow_steps()],
            page_guidance_rows=[r.to_dict() for r in self._page_guidance_rows()],
            status_legend_rows=self._status_legend_rows(),
            safe_action_rows=self._safe_action_rows(),
            unsafe_action_rows=self._unsafe_action_rows(),
            uat_checklist_rows=[r.to_dict() for r in self._uat_checklist_rows()],
            troubleshooting_rows=self._troubleshooting_rows(),
            glossary_rows=self._glossary_rows(),
            drilldown_links=self._drilldown_links(),
            safety_contract=dict(SAFETY_CONTRACT),
        )

    def _quick_start_steps(self) -> list[GuidanceStep]:
        return [
            GuidanceStep(1, "Open Unified Daily Trading Cockpit", "Start with the cockpit to read the final state, reason, next action, data truth, broker truth and runtime status.", "Clear final state visible", "If status is WAIT or UNSAFE, drill down before doing anything.", "commandcockpit"),
            GuidanceStep(2, "Verify Data and Broker Truth", "Check whether the dashboard is reading trusted/stale/missing data and whether broker/position truth is synchronized.", "Green or explicitly explained warning", "If data is stale, do not trust strategy, P&L or option-chain values.", "decisiontruth"),
            GuidanceStep(3, "Review Option Chain and Strategy Risk", "Use Option Chain Pro and Strategy Scenario before interpreting any options trade setup.", "Tradeability and payoff available", "If bid/ask, depth, IV/Greeks or exact legs are missing, treat risk as incomplete.", "optionchainpro"),
            GuidanceStep(4, "Check Execution and Position Risk", "After any trade, verify fills, protection, broker sync, spread value and exit trigger status.", "Execution safe and position protected", "If protection/fill/broker sync is unsafe, investigate immediately.", "executiontruth"),
            GuidanceStep(5, "Use Journal and Alerts for Review", "After market or after a risk event, review loss reason, improvement action and alert routing/siren state.", "Root cause and next rule visible", "Do not change strategy from one trade without replay/data-quality evidence.", "tradereviewjournal"),
        ]

    def _daily_workflow_steps(self) -> list[GuidanceStep]:
        return [
            GuidanceStep("Before Market", "Startup validation", "Confirm runtime, config governance, data truth, broker truth and alert/siren readiness.", "No critical red status", "Fix unsafe runtime/data/broker/alert state before trading.", "runtimecontrol"),
            GuidanceStep("During Market", "Action-first monitoring", "Watch the cockpit. Use Decision Truth for why/wait/no-trade, Option Chain Pro for liquidity, Execution Truth for fills, and Position Risk for active trades.", "All hard gates visible", "Do not manually chase trades from a watch state.", "commandcockpit"),
            GuidanceStep("After Entry", "Execution and protection verification", "Open Execution Truth and Position Risk to confirm fill, SL/target/protection, broker sync, and spread value.", "Execution safe", "If protection is missing or fill unverified, investigate immediately.", "executiontruth"),
            GuidanceStep("After Exit", "Booked P&L and root-cause review", "Use Trade Review Journal and Backtest Replay Trust to distinguish booked P&L, open/unrealized P&L and replay trust quality.", "P&L state clear", "Do not call an open unrealized loss a booked loss unless closed trade evidence exists.", "tradereviewjournal"),
            GuidanceStep("Post Market", "Learning and UAT review", "Complete the UAT checklist and capture recurring failure patterns as improvement actions.", "Checklist complete", "Avoid threshold changes without multi-day evidence.", "dashboardguide"),
        ]

    def _page_guidance_rows(self) -> list[PageGuidanceRow]:
        priority = [
            "commandcockpit", "decisiontruth", "optionchainpro", "strategyscenario", "executiontruth",
            "positionrisk", "backtestreplaytrust", "tradereviewjournal", "alertcenter", "dashboardguide", "productionreadiness", "runtimecontrol", "configgovernance",
        ]
        rows: list[PageGuidanceRow] = []
        for page_id in priority:
            page = self.page_by_id.get(page_id)
            if not page:
                continue
            guide = PRIMARY_PAGE_GUIDANCE.get(page_id, {})
            rows.append(PageGuidanceRow(
                page_id=page.page_id,
                title=page.title,
                nav_group=page.nav_group,
                purpose=guide.get("what_it_means") or page.description,
                when_to_open=guide.get("when_to_open", "Open when this page's domain is relevant to the current review."),
                safe_use=guide.get("safe_use", "Use as read-only supporting evidence."),
                unsafe_use=guide.get("unsafe_use", "Do not treat missing data as approval."),
                status_to_watch=self._status_to_watch(page_id),
                drilldown_anchor=f"#{page.page_id}",
            ))
        return rows

    @staticmethod
    def _status_to_watch(page_id: str) -> str:
        return {
            "commandcockpit": "Final State, Why, Next Action, Data Truth, Broker Truth, Runtime, Risk, Position",
            "decisiontruth": "Approved/Rejected/Wait reason, pricing truth, late-entry status, loss attribution",
            "optionchainpro": "Freshness, partial data, bid/ask spread, liquidity score, tradeability status",
            "strategyscenario": "Max profit/loss, breakeven, exact legs, unsupported/missing data reason",
            "executiontruth": "Fill verified, protection verified, broker synced, slippage, unsafe reason",
            "positionrisk": "Open vs booked P&L, protection, spread collapse, theta burn, IV crush, exit required",
            "backtestreplaytrust": "Replay truth mode, option data coverage, manifest, trust warnings, P&L trusted",
            "tradereviewjournal": "P&L state, primary loss reason, root cause, improvement action, next-time rule",
            "alertcenter": "Critical alerts, siren eligible, Telegram eligible, suppressed diagnostics, acknowledgement",
            "runtimecontrol": "Runtime lifecycle, shutdown stages, raw main.py safety, broker/order safety flags",
            "configgovernance": "Protected path, masked diff, approval status, backup, rollback",
        }.get(page_id, "Published page status and empty-state warnings")

    @staticmethod
    def _status_legend_rows() -> list[dict[str, str]]:
        return [
            {"status": "GREEN / PASS / SAFE", "meaning": "The page has enough trusted published evidence for this specific status.", "user_action": "Continue monitoring or follow the shown next action."},
            {"status": "AMBER / WAIT / WARNING", "meaning": "A condition is incomplete, stale, risky or not yet confirmed.", "user_action": "Wait, drill down, or verify the relevant truth page before acting."},
            {"status": "RED / UNSAFE / BLOCK / EXIT", "meaning": "A hard safety, execution, data, broker or risk problem exists.", "user_action": "Do not enter new trades. Investigate immediately; for open positions verify exit/protection rules."},
            {"status": "DATA_MISSING", "meaning": "The dashboard does not have published rows for this page/filter.", "user_action": "Do not assume zero risk or zero P&L. Generate/verify the source dataset first."},
        ]

    @staticmethod
    def _safe_action_rows() -> list[dict[str, str]]:
        return [
            {"action": "Wait when final state says WAIT", "reason": "WAIT means a required condition is not complete yet; it is not a trade signal."},
            {"action": "Verify Execution Truth after any entry/exit", "reason": "Broker acknowledgement, fill verification, protection and slippage determine execution safety."},
            {"action": "Separate booked P&L from open unrealized P&L", "reason": "Open positions can change; closed/booked trades require exit evidence."},
            {"action": "Use replay trust before learning from backtests", "reason": "Real option premium replay is more reliable than index-proxy or partial-data replay."},
            {"action": "Use Config Governance for protected changes", "reason": "Risk/live/broker/credential settings require approval, backup and masked audit."},
        ]

    @staticmethod
    def _unsafe_action_rows() -> list[dict[str, str]]:
        return [
            {"action": "Do not manually enter from TRADE_WATCH", "risk": "Watch states are informational and may still fail MTF, EV, POP, data or liquidity gates."},
            {"action": "Do not trust P&L when fill/protection/broker sync is unsafe", "risk": "Displayed values can be stale or incomplete until broker/order truth is verified."},
            {"action": "Do not assume missing option-chain rows mean no risk", "risk": "Missing data means unknown, not safe."},
            {"action": "Do not tune rules from one loss", "risk": "Single-trade tuning can overfit. Use journal, replay trust and multi-day evidence."},
            {"action": "Do not store or expose plaintext secrets in dashboard workflows", "risk": "Use vault/config governance references and masked diffs."},
        ]

    @staticmethod
    def _uat_checklist_rows() -> list[UatChecklistRow]:
        specs = [
            ("Startup validation", "Dashboard opens without forcing old developer login flow", "Runtime Control and main dashboard render", "No auth loop for developer profiles", "Check auth/runtime config and logs", "runtimecontrol"),
            ("Data truth validation", "Selected symbol has data truth/freshness status", "Cockpit/Decision Truth show data status", "No stale/missing truth hidden as success", "Fix feed/source before reviewing trades", "commandcockpit"),
            ("Broker truth validation", "Broker sync status is visible for active/executed positions", "Execution Truth shows broker synced/unsafe reason", "Mismatch is red/unsafe", "Reconcile broker vs internal state", "executiontruth"),
            ("Decision truth validation", "Approved/rejected/wait decision has clear why and next action", "Decision Truth journey rows present", "No UNKNOWN reason without explanation", "Trace decision inputs and gates", "decisiontruth"),
            ("Option chain validation", "CE/PE ladder has freshness, bid/ask and tradeability status", "Option Chain Pro rows or empty-state warning", "No fake rows displayed", "Fix option-chain publisher", "optionchainpro"),
            ("Execution safety validation", "Fill/protection/slippage/broker sync are visible", "Execution Truth safety status", "Unsafe states block confidence", "Investigate execution lifecycle", "executiontruth"),
            ("Position risk validation", "Open position risk and booked/unrealized P&L are separated", "Position Risk shows classification", "Protection missing is not green", "Protect/exit according to rules", "positionrisk"),
            ("Alert/siren validation", "Critical events classify siren/Telegram eligibility", "Alert Center shows policy rows", "Routine diagnostics are suppressed", "Review notification policy", "alertcenter"),
            ("Backtest/replay validation", "Replay truth mode and option data coverage are visible", "Replay Trust shows real/partial/proxy/missing", "Proxy results are clearly warned", "Use CMV/real option data", "backtestreplaytrust"),
            ("Trade review validation", "Closed/open trades and loss reasons are separated", "Journal shows root cause and improvement action", "No fake trade rows", "Review after market close", "tradereviewjournal"),
        ]
        return [UatChecklistRow(*s) for s in specs]

    @staticmethod
    def _troubleshooting_rows() -> list[dict[str, str]]:
        return [
            {"problem": "Dashboard shows DATA_MISSING", "likely_cause": "No published rows exist for selected symbol/date/mode.", "safe_resolution": "Run the relevant collector/scan/backtest job, then refresh. Do not interpret missing rows as zero risk."},
            {"problem": "P&L looks wrong", "likely_cause": "Open unrealized vs booked closed state, stale quotes, missing fill, or broker desync.", "safe_resolution": "Open Execution Truth and Position Risk before trusting P&L."},
            {"problem": "Trade rejected in strong trend", "likely_cause": "MTF, EV/POP, option liquidity, expiry/premium decay, or data truth gate failed.", "safe_resolution": "Open Decision Truth, Option Chain Pro and Strategy Scenario to identify the blocking gate."},
            {"problem": "Siren did not play", "likely_cause": "Browser audio activation/mute/snooze policy or event is not siren eligible.", "safe_resolution": "Open Alert Center and check siren metadata and event eligibility."},
            {"problem": "Backtest result looks too optimistic", "likely_cause": "Index-proxy replay, partial option premium coverage, or missing replay manifest.", "safe_resolution": "Open Backtest Replay Trust and verify replay truth mode before learning from the result."},
        ]

    @staticmethod
    def _glossary_rows() -> list[dict[str, str]]:
        return [
            {"term": "Decision Truth", "meaning": "The explainable record of why the system approved, rejected or waited."},
            {"term": "Data Truth", "meaning": "Freshness, completeness and reliability status of market/option-chain data used by dashboard and decisions."},
            {"term": "Broker Truth", "meaning": "Broker/order/position reconciliation evidence used to confirm real or paper execution state."},
            {"term": "Open Unrealized P&L", "meaning": "Current mark-to-market for an open position; it is not booked until the trade is closed."},
            {"term": "Booked Closed P&L", "meaning": "P&L from a closed trade with exit evidence."},
            {"term": "Replay Truth Mode", "meaning": "Whether replay used real option premium, partial option data, index proxy, missing data, or unknown source."},
            {"term": "Siren Eligible", "meaning": "A critical event that should trigger browser-side emergency sound metadata when user/browser policy permits."},
        ]

    def _drilldown_links(self) -> list[dict[str, str]]:
        ids = ["commandcockpit", "decisiontruth", "optionchainpro", "strategyscenario", "executiontruth", "positionrisk", "backtestreplaytrust", "tradereviewjournal", "alertcenter", "dashboardguide", "productionreadiness", "runtimecontrol", "configgovernance"]
        return [_page_link(pid, self.page_by_id[pid].title if pid in self.page_by_id else pid) for pid in ids]


def build_dashboard_guidance(selected_symbol: str = "ALL", mode: str = "ALL", user_role: str = "VIEWER") -> DashboardGuidanceDataContract:
    return DashboardGuidanceBuilder().build(selected_symbol=selected_symbol, mode=mode, user_role=user_role)
