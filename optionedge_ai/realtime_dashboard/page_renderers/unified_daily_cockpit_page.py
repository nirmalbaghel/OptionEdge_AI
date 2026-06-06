"""Registry-backed Unified Daily Trading Cockpit renderer.

Static page shell only. It renders placeholders/empty states and is populated by
published dashboard payloads. It does not call broker/Kite/Telegram/order APIs
and does not recompute decisions.
"""
from __future__ import annotations

from html import escape
from typing import Any

COCKPIT_SECTION_IDS: tuple[str, ...] = (
    "unifiedCockpitPage",
    "unifiedCockpitActionBanner",
    "unifiedCockpitCriticalCards",
    "unifiedCockpitDrilldowns",
    "unifiedCockpitGuidancePanel",
    "unifiedCockpitEmptyState",
    "unifiedCockpitSafetyContract",
)

CRITICAL_CARD_IDS: tuple[str, ...] = (
    "marketStateCard",
    "tradableOpportunityCard",
    "strategySetupCard",
    "activePositionCard",
    "riskCapitalCard",
    "dataBrokerTruthCard",
    "runtimeHealthCard",
    "alertsSafetyCard",
    "backtestTruthCard",
    "latencyCard",
)

DRILLDOWN_LINKS: tuple[tuple[str, str, str], ...] = (
    ("Decision Truth Journey", "decisiontruth", "Full why/approve/reject/wait evidence"),
    ("Execution Truth / Order Blotter", "executiontruth", "Order lifecycle, fill/protection/broker sync and slippage truth"),
    ("Runtime Control Panel", "runtimecontrol", "Runtime binding and graceful shutdown"),
    ("Config Governance", "configgovernance", "Protected config approval workflow"),
    ("User Rights", "userrights", "Admin role/session governance"),
    ("Option Chain Pro", "optionchain", "CE/PE ladder, OI, IV, Greeks, liquidity"),
    ("Position Control", "positioncontrol", "Open position truth and protection status"),
    ("Exit Intelligence", "exit", "Spread-value exit truth and next exit action"),
    ("Backtest Replay Pro", "backtestreplay", "Replay decision journey"),
    ("Data Truth Monitor", "datatruth", "Freshness and data-source truth"),
    ("Broker Truth Monitor", "brokertruth", "Broker sync/fill/protection truth"),
    ("Capital Safety", "capital", "Capital, risk and daily loss state"),
    ("Alerts Center", "alerts", "Safety alerts and notification trail"),
)


def _badge(value: Any) -> str:
    text = str(value or "UNKNOWN")
    upper = text.upper()
    css = "info"
    if upper in {"TRADE", "APPROVED", "RUNNING", "REAL", "PASS", "SAFE", "SYNCED", "OK", "PAPER", "HOLD_SAFE", "TRADE_WORTHY"}:
        css = "pass"
    if upper in {"WAIT", "NO_TRADE", "RUNTIME_OFF", "DATA_MISSING", "PAUSED", "PARTIAL", "PROXY", "WARN", "WARNING", "PENDING", "NOT_BOUND"}:
        css = "warn"
    if upper in {"EXIT", "UNSAFE", "DATA_UNSAFE", "FAILED", "FAIL", "REJECTED", "BLOCKED", "BREACH", "CRITICAL"}:
        css = "fail"
    return f"<span class='dtjModeBadge {css}'>{escape(text)}</span>"


def _cell(value: Any) -> str:
    if value in (None, "", []):
        return "—"
    if isinstance(value, bool):
        return _badge("YES" if value else "NO")
    if isinstance(value, list):
        return escape(", ".join(str(v) for v in value)) or "—"
    return escape(str(value))


def _action_cell(title: str, value: str, detail: str) -> str:
    return (
        "<div class='dtjActionCell cockpitActionCell'>"
        f"<span class='dtjActionLabel'>{escape(title)}</span>"
        f"<strong>{_badge(value)}</strong>"
        f"<small>{escape(detail)}</small>"
        "</div>"
    )


def _critical_card(card_id: str, title: str, value: str, detail: str, next_action: str, page_id: str) -> str:
    return (
        f"<section id='{escape(card_id)}' class='dtjPanel cockpitCard' data-drilldown='{escape(page_id)}'>"
        f"<h3>{escape(title)}</h3>"
        f"<div class='cockpitCardValue'>{_badge(value)}</div>"
        f"<p class='muted'>{escape(detail)}</p>"
        f"<a class='cockpitDrillLink' data-target-page='{escape(page_id)}' href='#{escape(page_id)}'>{escape(next_action)}</a>"
        "</section>"
    )


def render_unified_daily_cockpit_page(context: dict | None = None) -> str:
    data = context or {}
    action = data.get("action_banner") or {}
    cards = data.get("critical_cards") or []
    if not cards:
        default_cards = [
            ("marketStateCard", "Market State", "DATA_MISSING", "No published market state found yet.", "Open Decision Truth", "decisiontruth"),
            ("tradableOpportunityCard", "Tradable Opportunity", "WAIT", "Runtime scan must publish tradability evidence.", "Open Decision Truth", "decisiontruth"),
            ("strategySetupCard", "Strategy / Setup", "NO_TRADE", "No selected strategy in published payload.", "Open Decision Truth", "decisiontruth"),
            ("activePositionCard", "Active Position", "NO_OPEN_POSITION", "No open position row found.", "Open Position Control", "positioncontrol"),
            ("riskCapitalCard", "Risk & Capital", "UNKNOWN", "Capital/risk status will appear after scan reports.", "Open Capital Safety", "capital"),
            ("dataBrokerTruthCard", "Data/Broker Truth", "UNKNOWN", "Data and broker truth chips appear here.", "Open Data Truth", "datatruth"),
            ("runtimeHealthCard", "Runtime Health", "RUNTIME_OFF", "No runtime binding detected in payload.", "Open Runtime Control", "runtimecontrol"),
            ("alertsSafetyCard", "Alerts / Safety", "NO_ALERTS", "Critical safety alerts appear here.", "Open Alerts Center", "alerts"),
            ("backtestTruthCard", "Backtest Truth", "UNKNOWN", "Proxy/partial/real backtest mode appears here.", "Open Backtest Replay", "backtestreplay"),
            ("latencyCard", "Latency", "UNKNOWN", "Decision latency summary appears here.", "Open Latency Details", "decisiontruth"),
        ]
    else:
        default_cards = [
            (
                str(card.get("card_id") or CRITICAL_CARD_IDS[min(i, len(CRITICAL_CARD_IDS)-1)]),
                str(card.get("title") or "Card"),
                str(card.get("value") or "UNKNOWN"),
                str(card.get("detail") or ""),
                str(card.get("next_action") or "Open drilldown"),
                str(card.get("drilldown_page") or "decisiontruth"),
            )
            for i, card in enumerate(cards)
        ]
    card_html = "".join(_critical_card(*card) for card in default_cards)
    drilldown_rows = "".join(
        "<tr>"
        f"<td>{escape(title)}</td>"
        f"<td><a class='cockpitDrillLink' data-target-page='{escape(page_id)}' href='#{escape(page_id)}'>{escape(page_id)}</a></td>"
        f"<td>{escape(desc)}</td>"
        "</tr>"
        for title, page_id, desc in DRILLDOWN_LINKS
    )
    final_state = str(action.get("final_state") or data.get("final_decision") or "DATA_MISSING")
    empty = data.get("empty_state") or {"is_empty": True}
    empty_style = "" if bool(empty.get("is_empty", True)) else "display:none"
    safety = data.get("safety_contract") or {
        "read_published_snapshots_only": True,
        "broker_kite_call": False,
        "telegram_api_call": False,
        "order_api_call": False,
        "decision_recompute_from_dashboard": False,
        "runtime_start_from_cockpit": False,
        "fake_dummy_values": False,
    }
    safety_rows = "".join(
        "<tr>"
        f"<td>{escape(str(k))}</td>"
        f"<td>{_badge('TRUE' if v is True else 'FALSE' if v is False else str(v))}</td>"
        "</tr>"
        for k, v in safety.items()
    )
    return f"""
<section id="unifiedCockpitPage" class="decisionTruthPage unifiedCockpitPage" data-page-id="commandcockpit" data-readonly="true">
  <div class="dtjHeader cockpitHeader">
    <div>
      <div class="dtjBrand">OptionEdge_AI • Unified Daily Trading Cockpit</div>
      <h2>Unified Daily Trading Cockpit</h2>
      <p>Action-first daily workspace built from already-published snapshots. No broker call, no runtime start, no decision recompute.</p>
    </div>
    <div class="dtjReadOnlyPill">Selected Symbol: {_cell(data.get('selected_symbol', 'ALL'))}</div>
  </div>

  <section id="unifiedCockpitActionBanner" class="dtjActionBanner cockpitActionBanner">
    {_action_cell('Final State', final_state, 'TRADE / WAIT / NO_TRADE / EXIT / UNSAFE / PAUSED / RUNTIME_OFF')}
    {_action_cell('Why', str(action.get('why') or data.get('why') or 'No published reason yet'), 'Primary reason from published truth')}
    {_action_cell('Next Action', str(action.get('next_action') or data.get('next_action') or 'Start runtime/market scan'), 'User-facing safe action')}
    {_action_cell('Data Truth', str(action.get('data_truth') or 'UNKNOWN'), 'Freshness / reliability')}
    {_action_cell('Broker Truth', str(action.get('broker_truth') or 'UNKNOWN'), 'Broker/fill/protection')}
    {_action_cell('Runtime Status', str(action.get('runtime_status') or 'RUNTIME_OFF'), 'Auth/runtime binding state')}
    {_action_cell('Risk Status', str(action.get('risk_status') or 'UNKNOWN'), 'Risk/capital/exit truth')}
    {_action_cell('Position Status', str(action.get('position_status') or 'NO_OPEN_POSITION'), 'Current open position state')}
  </section>

  <section id="unifiedCockpitEmptyState" class="dtjEmptyGuidance cockpitEmptyState" style="{escape(empty_style)}">
    <h3>Safe Empty State: {_cell(empty.get('safe_state', 'DATA_MISSING'))}</h3>
    <p>No fake zeros are shown. Missing data: {_cell(empty.get('missing_data', ['latest_decision_truth']))}</p>
    <ul>
      <li>{escape(str(empty.get('how_generated', 'Run a PAPER market scan to publish decision truth.')))}</li>
      <li>{escape(str(empty.get('user_action', 'Open Runtime Control Panel or wait for next scan.')))}</li>
    </ul>
  </section>

  <section id="unifiedCockpitCriticalCards" class="cockpitCardGrid">
    {card_html}
  </section>

  <div class="dtjMainGrid cockpitMainGrid">
    <section id="unifiedCockpitGuidancePanel" class="dtjPanel cockpitGuidancePanel">
      <h3>Daily UAT Guidance</h3>
      <p>This page is the daily starting point. A normal user should understand within 10 seconds whether the system is preparing, waiting, in trade, exiting, unsafe, paused, or runtime-off.</p>
      <ul>
        <li><b>Green</b>: proceed/healthy/real/safe.</li>
        <li><b>Amber</b>: wait, proxy, partial, runtime-off, or data missing.</li>
        <li><b>Red</b>: unsafe, exit, blocked, failed, or critical.</li>
        <li>When WAIT appears: use the drilldown link and do not manually chase.</li>
        <li>When UNSAFE or EXIT appears: inspect Data Truth, Broker Truth, Exit Intelligence and Runtime Control first.</li>
      </ul>
      <p class="muted">Reads only published dashboard snapshots: decision truth, runtime status, capital/trade rows, alerts, data truth and broker truth.</p>
    </section>
    <section id="unifiedCockpitSafetyContract" class="dtjPanel cockpitSafetyPanel">
      <h3>Safety Contract</h3>
      <div class="tableWrap"><table class="proTable"><thead><tr><th>Contract</th><th>Value</th></tr></thead><tbody>{safety_rows}</tbody></table></div>
    </section>
  </div>

  <section id="unifiedCockpitDrilldowns" class="dtjPanel cockpitDrilldowns">
    <h3>Drilldown Links</h3>
    <div class="tableWrap"><table class="proTable"><thead><tr><th>Drilldown</th><th>Page</th><th>Purpose</th></tr></thead><tbody>{drilldown_rows}</tbody></table></div>
  </section>
</section>
"""
