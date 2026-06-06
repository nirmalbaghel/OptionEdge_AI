"""Registry-backed Strategy Payoff + Scenario Matrix renderer.

Static/read-only page shell only. It renders a supplied StrategyScenarioDataContract
and never calls broker/Kite/Telegram/order APIs or recomputes decisions.
"""
from __future__ import annotations

from html import escape
from typing import Any

STRATEGY_SCENARIO_SECTION_IDS: tuple[str, ...] = (
    "strategyScenarioPage",
    "strategyScenarioRiskBanner",
    "strategyScenarioLegTable",
    "strategyScenarioPayoffTable",
    "strategyScenarioMatrix",
    "strategyScenarioGreeks",
    "strategyScenarioIvShift",
    "strategyScenarioThetaDecay",
    "strategyScenarioUnavailable",
    "strategyScenarioSafetyContract",
)


def _cell(value: Any) -> str:
    if value in (None, "", []):
        return "—"
    if isinstance(value, bool):
        return _badge("TRUE" if value else "FALSE")
    if isinstance(value, float):
        return escape(str(round(value, 4)))
    if isinstance(value, list):
        return escape(", ".join(str(x) for x in value)) or "—"
    return escape(str(value))


def _badge(value: Any) -> str:
    text = str(value or "UNKNOWN")
    up = text.upper()
    css = "info"
    if up in {"TRUE", "AVAILABLE", "PUBLISHED_LEG_DATA", "SCENARIO_AVAILABLE", "OK", "SAFE"}:
        css = "pass"
    elif up in {"MISSING_LEG_DATA", "UNSUPPORTED_STRATEGY_STRUCTURE", "DATA_MISSING", "SCENARIO_UNAVAILABLE", "FALSE"}:
        css = "fail"
    elif up in {"UNKNOWN", "PARTIAL", "WATCH"}:
        css = "warn"
    return f"<span class='dtjBadge {css}'>{escape(text)}</span>"


def _table(rows: list[dict[str, Any]], columns: list[tuple[str, str]], empty: str) -> str:
    head = "".join(f"<th>{escape(label)}</th>" for _, label in columns)
    if not rows:
        body = f"<tr><td colspan='{len(columns)}'>{escape(empty)}</td></tr>"
    else:
        body = "".join("<tr>" + "".join(f"<td>{_cell(row.get(key))}</td>" for key, _ in columns) + "</tr>" for row in rows[:500])
    return f"<div class='tableWrap'><table class='proTable'><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>"


def render_strategy_scenario_page(context: dict | None = None) -> str:
    data = context or {}
    legs = data.get("legs") or []
    payoff = data.get("payoff_points") or []
    scenarios = data.get("scenario_matrix") or []
    greeks = data.get("greek_impact_rows") or []
    iv_rows = data.get("iv_shift_rows") or []
    theta_rows = data.get("theta_decay_rows") or []
    empty = data.get("empty_state") or {"is_empty": not bool(payoff), "message": "No strategy scenario rows found.", "fake_rows": False}
    safety = data.get("safety_contract") or {
        "read_published_rows_only": True,
        "broker_kite_call": False,
        "telegram_api_call": False,
        "order_api_call": False,
        "decision_recompute_from_dashboard": False,
        "fake_dummy_values": False,
    }
    leg_cols = [("side", "Side"), ("option_type", "Type"), ("instrument_type", "Instr"), ("strike", "Strike"), ("entry_price", "Entry"), ("price", "Price"), ("premium", "Premium"), ("quantity", "Qty"), ("expiry", "Expiry")]
    payoff_cols = [("underlying_price", "Underlying"), ("estimated_pnl", "Est. P&L")]
    scenario_cols = [("price_move_pct", "Move %"), ("underlying_price", "Underlying"), ("iv_shift_points", "IV Shift"), ("time_shift", "Time"), ("estimated_pnl", "Est. P&L"), ("theta_impact", "Theta"), ("iv_impact", "IV Impact"), ("data_truth_status", "Truth")]
    greeks_cols = [("delta", "Delta"), ("gamma", "Gamma"), ("theta", "Theta"), ("vega", "Vega"), ("iv", "IV"), ("source", "Source")]
    iv_cols = [("iv_shift_points", "IV Shift"), ("vega", "Vega"), ("estimated_iv_impact", "Estimated Impact")]
    theta_cols = [("time_shift", "Time"), ("theta", "Theta"), ("estimated_theta_impact", "Estimated Impact")]
    safety_rows = "".join(f"<tr><td>{escape(str(k))}</td><td>{_badge('TRUE' if v is True else 'FALSE' if v is False else str(v))}</td></tr>" for k, v in safety.items())
    unavailable_style = "" if empty.get("is_empty") else "display:none"
    be_text = ", ".join(str(x) for x in (data.get("breakeven_points") or [])) or "—"
    return f"""
<section id="strategyScenarioPage" class="decisionTruthPage strategyScenarioPage" data-page-id="strategyscenario" data-readonly="true">
  <div class="dtjHeader"><div><div class="eyebrow">OptionEdge_AI • Options Intelligence</div><h2>Strategy Payoff + Scenario Matrix</h2><p>Read-only payoff, Greeks and scenario view built only from already-published strategy/leg/option-chain/position rows.</p></div><div>{_badge(data.get('data_truth_status', 'UNKNOWN'))}</div></div>

  <section id="strategyScenarioRiskBanner" class="dtjHero">
    <div class="dtjHeroMain"><span class="label">Strategy</span><strong>{_cell(data.get('strategy'))}</strong><p>Trade: {_cell(data.get('trade_id'))} • Decision: {_cell(data.get('decision_id'))}</p></div>
    <div class="dtjHeroGrid">
      <div><span>Symbol</span><b>{_cell(data.get('selected_symbol'))}</b></div><div><span>Expiry</span><b>{_cell(data.get('expiry'))}</b></div><div><span>Underlying</span><b>{_cell(data.get('underlying_ltp'))}</b></div><div><span>Max Profit</span><b>{_cell(data.get('max_profit'))}</b></div><div><span>Max Loss</span><b>{_cell(data.get('max_loss'))}</b></div><div><span>Breakeven</span><b>{escape(be_text)}</b></div><div><span>RR</span><b>{_cell(data.get('rr_ratio'))}</b></div><div><span>POP / EV</span><b>{_cell(data.get('probability_of_profit'))} / {_cell(data.get('expected_value'))}</b></div>
    </div>
  </section>

  <section id="strategyScenarioUnavailable" class="dtjEmptyGuidance" style="{escape(unavailable_style)}"><h3>Unavailable State: {_cell(data.get('unavailable_reason'))}</h3><p>{escape(str(empty.get('message', 'Scenario unavailable.')))}</p><p>{escape(str(empty.get('missing_data_policy', 'No fake rows are generated.')))}</p></section>
  <section id="strategyScenarioLegTable" class="dtjPanel"><h3>Leg Table</h3>{_table(legs, leg_cols, 'No exact published leg data found. No fake legs are generated.')}</section>
  <section id="strategyScenarioPayoffTable" class="dtjPanel"><h3>Payoff Points</h3>{_table(payoff, payoff_cols, 'No payoff points available.')}</section>
  <section id="strategyScenarioMatrix" class="dtjPanel"><h3>Scenario Matrix</h3>{_table(scenarios, scenario_cols, 'No scenario matrix rows available.')}</section>
  <section id="strategyScenarioGreeks" class="dtjPanel"><h3>Greeks Impact</h3>{_table(greeks, greeks_cols, 'No published Greeks impact rows.')}</section>
  <section id="strategyScenarioIvShift" class="dtjPanel"><h3>IV Shift</h3>{_table(iv_rows, iv_cols, 'No IV shift rows.')}</section>
  <section id="strategyScenarioThetaDecay" class="dtjPanel"><h3>Theta Decay</h3>{_table(theta_rows, theta_cols, 'No theta decay rows.')}</section>
  <section id="strategyScenarioSafetyContract" class="dtjPanel"><h3>Safety Contract</h3><p class="muted">No broker/Kite/Telegram/order API from this page. No decision recompute. Published rows only.</p><div class="tableWrap"><table class="proTable"><thead><tr><th>Contract</th><th>Value</th></tr></thead><tbody>{safety_rows}</tbody></table></div></section>
</section>
"""
