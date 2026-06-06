"""Registry-backed Position Risk Monitor renderer.

Static dashboard shell only. It renders supplied position risk payloads and empty
states. It does not call broker/Kite/Telegram/order APIs and does not recompute
decisions or positions.
"""
from __future__ import annotations

from html import escape
from typing import Any

POSITION_RISK_SECTION_IDS: tuple[str, ...] = (
    "positionRiskPage",
    "positionRiskSummary",
    "positionRiskLegTable",
    "positionRiskPayoffTable",
    "positionRiskScenarioTable",
    "positionRiskGreeksTable",
    "positionRiskProtectionTable",
    "positionRiskExitTable",
    "positionRiskEmptyState",
    "positionRiskSafetyContract",
)


def _badge(value: Any) -> str:
    text = str(value or "UNKNOWN")
    upper = text.upper()
    css = "info"
    if upper in {"PROTECTED_SAFE", "HOLD_SAFE", "POSITION_CLOSED", "TRUE", "YES", "OK", "PUBLISHED_LEG_DATA"}:
        css = "pass"
    elif upper in {"TARGET_NEAR", "SL_NEAR", "THETA_BURN_RISK", "IV_CRUSH_RISK", "DATA_MISSING", "UNKNOWN", "NO_POSITION_RISK_ROWS"}:
        css = "warn"
    elif upper in {"UNPROTECTED_UNSAFE", "FILL_UNVERIFIED_UNSAFE", "SPREAD_COLLAPSE_EXIT_REQUIRED", "MISSING_LEG_DATA"} or upper.endswith("UNSAFE"):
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


def _summary_card(title: str, value: Any, detail: str = "") -> str:
    return (
        "<section class='dtjPanel positionRiskCard'>"
        f"<h3>{escape(title)}</h3>"
        f"<div class='cockpitCardValue'>{_badge(value)}</div>"
        f"<p class='muted'>{escape(detail)}</p>"
        "</section>"
    )


def _table(rows: list[dict[str, Any]], columns: list[tuple[str, str]], empty: str) -> str:
    if not rows:
        body = f"<tr><td colspan='{len(columns)}'>{escape(empty)}</td></tr>"
    else:
        body = "".join(
            "<tr>" + "".join(f"<td>{_cell(row.get(key))}</td>" for key, _ in columns) + "</tr>"
            for row in rows[:300]
        )
    head = "".join(f"<th>{escape(title)}</th>" for _, title in columns)
    return f"<div class='tableWrap'><table class='proTable'><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>"


def render_position_risk_page(context: dict | None = None) -> str:
    data = context or {}
    summary = data.get("summary") or {}
    positions = data.get("position_rows") or []
    legs = data.get("leg_summary") or []
    profiles = data.get("payoff_profiles") or []
    scenarios = data.get("scenario_rows") or []
    greeks = data.get("greeks_rows") or []
    protection = data.get("protection_rows") or []
    exits = data.get("exit_trigger_rows") or []
    empty = data.get("empty_state") or {"is_empty": not bool(positions), "message": "No published position rows yet.", "fake_zeros": False}
    safety = data.get("safety_contract") or {
        "read_published_rows_only": True,
        "broker_kite_call": False,
        "telegram_api_call": False,
        "order_api_call": False,
        "decision_recompute_from_dashboard": False,
        "payoff_uses_published_leg_data_only": True,
        "fake_dummy_values": False,
    }
    empty_style = "" if empty.get("is_empty") else "display:none"
    position_cols = [
        ("trade_id", "Trade ID"), ("symbol", "Symbol"), ("strategy", "Strategy"), ("status", "Status"),
        ("pnl_state", "P&L State"), ("entry_spread_value", "Entry Spread"), ("current_spread_value", "Current Spread"),
        ("unrealized_pnl", "Unrealized P&L"), ("booked_pnl", "Booked P&L"), ("risk_classification", "Risk"),
        ("exit_truth_state", "Exit Truth"), ("next_action", "Next Action"),
    ]
    leg_cols = [("trade_id", "Trade ID"), ("leg_no", "Leg"), ("tradingsymbol", "Trading Symbol"), ("option_type", "Type"), ("side", "Side"), ("strike", "Strike"), ("entry_price", "Entry"), ("quantity", "Qty")]
    payoff_cols = [("trade_id", "Trade ID"), ("available", "Available"), ("unavailable_reason", "Unavailable Reason"), ("max_profit", "Max Profit"), ("max_loss", "Max Loss"), ("breakeven", "Breakeven"), ("data_truth_status", "Data Truth"), ("calculation_source", "Source")]
    scenario_cols = [("trade_id", "Trade ID"), ("symbol", "Symbol"), ("price_move_pct", "Move %"), ("underlying_price", "Underlying"), ("estimated_pnl", "Estimated P&L"), ("theta_impact", "Theta Impact"), ("iv_impact", "IV Impact")]
    greeks_cols = [("trade_id", "Trade ID"), ("symbol", "Symbol"), ("delta", "Delta"), ("gamma", "Gamma"), ("theta", "Theta"), ("vega", "Vega"), ("iv", "IV"), ("timestamp", "Timestamp")]
    protection_cols = [("trade_id", "Trade ID"), ("symbol", "Symbol"), ("protection_status", "Protection"), ("sl_verified", "SL Verified"), ("target_verified", "Target Verified"), ("fill_verified", "Fill Verified"), ("risk_classification", "Risk"), ("next_action", "Next Action")]
    exit_cols = [("trade_id", "Trade ID"), ("symbol", "Symbol"), ("exit_truth_state", "Exit Truth"), ("exit_required", "Exit Required"), ("exit_reason", "Exit Reason"), ("theta_burn_risk", "Theta Risk"), ("iv_crush_risk", "IV Risk"), ("next_action", "Next Action")]
    safety_rows = "".join(
        "<tr>" + f"<td>{escape(str(k))}</td><td>{_badge('TRUE' if v is True else 'FALSE' if v is False else str(v))}</td>" + "</tr>"
        for k, v in safety.items()
    )
    return f"""
<section id="positionRiskPage" class="decisionTruthPage positionRiskPage" data-page-id="positionrisk" data-readonly="true">
  <div class="dtjHeader positionRiskHeader">
    <div>
      <div class="dtjBrand">OptionEdge_AI • Position Risk Monitor</div>
      <h2>Position Risk Monitor</h2>
      <p>Professional open-position risk, payoff, Greeks, protection and exit-trigger view built from already-published rows only.</p>
    </div>
    <div class="dtjReadOnlyPill">Selected Symbol: {_cell(data.get('selected_symbol', 'ALL'))}</div>
  </div>

  <section id="positionRiskSummary" class="cockpitCardGrid positionRiskSummary">
    {_summary_card('Overall Risk Status', data.get('risk_status', 'DATA_MISSING'), 'Current risk classification from published position truth.')} 
    {_summary_card('Open Positions', summary.get('open_positions', 0), 'Open unrealized positions.')} 
    {_summary_card('Closed Positions', summary.get('closed_positions', 0), 'Booked/closed positions.')} 
    {_summary_card('Unrealized P&L', summary.get('unrealized_pnl', '—'), 'Open P&L separated from booked P&L.')} 
    {_summary_card('Booked P&L', summary.get('booked_pnl', '—'), 'Closed/booked P&L only.')} 
    {_summary_card('Payoff Profiles', summary.get('payoff_available_count', 0), 'Profiles generated only when published legs exist.')} 
  </section>

  <section id="positionRiskEmptyState" class="dtjEmptyGuidance positionRiskEmptyState" style="{escape(empty_style)}">
    <h3>Safe Empty State: {_cell(empty.get('safe_state', 'NO_POSITION_RISK_ROWS'))}</h3>
    <p>{escape(str(empty.get('message', 'No published position rows found.')))}</p>
    <ul><li>{escape(str(empty.get('how_generated', 'Rows appear after paper/live positions and risk reports are published.')))}</li><li>No fake zeros are shown: {_badge(str(empty.get('fake_zeros', False)).upper())}</li><li>{escape(str(empty.get('payoff_policy', 'No fake payoff is generated when leg data is missing.')))}</li></ul>
  </section>

  <section class="dtjPanel"><h3>Position Summary</h3>{_table(positions, position_cols, 'No position risk rows found for selected filters.')}</section>
  <section id="positionRiskLegTable" class="dtjPanel"><h3>Leg Summary</h3>{_table(legs, leg_cols, 'No published leg rows found. Payoff remains unavailable without leg data.')}</section>
  <section id="positionRiskPayoffTable" class="dtjPanel"><h3>Payoff / Risk Profile</h3>{_table(profiles, payoff_cols, 'No payoff profile available. Missing exact published leg data.')}</section>
  <section id="positionRiskScenarioTable" class="dtjPanel"><h3>Scenario Table</h3>{_table(scenarios, scenario_cols, 'No scenario rows available. They are generated only from published leg data.')}</section>
  <section id="positionRiskGreeksTable" class="dtjPanel"><h3>Greeks Table</h3>{_table(greeks, greeks_cols, 'No published Greeks rows found yet.')}</section>
  <section id="positionRiskProtectionTable" class="dtjPanel"><h3>Protection Verification</h3>{_table(protection, protection_cols, 'No protection verification rows found yet.')}</section>
  <section id="positionRiskExitTable" class="dtjPanel"><h3>Exit Trigger Status</h3>{_table(exits, exit_cols, 'No exit-trigger rows found yet.')}</section>

  <section id="positionRiskSafetyContract" class="dtjPanel positionRiskSafetyContract">
    <h3>Safety Contract</h3>
    <p class="muted">No broker/Kite/Telegram/order API from this page. No decision recompute. Read-only published position rows only.</p>
    <div class="tableWrap"><table class="proTable"><thead><tr><th>Contract</th><th>Value</th></tr></thead><tbody>{safety_rows}</tbody></table></div>
  </section>
</section>
"""
