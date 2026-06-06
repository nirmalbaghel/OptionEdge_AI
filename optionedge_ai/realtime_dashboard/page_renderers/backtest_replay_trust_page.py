"""Registry-backed Backtest Replay Pro / Replay Trust renderer.

Static/read-only UX. It renders a supplied BacktestReplayTrustDataContract and
never calls broker APIs, fetches historical data, sends Telegram messages,
places orders or recomputes decisions.
"""
from __future__ import annotations

from html import escape
from typing import Any

BACKTEST_REPLAY_TRUST_SECTION_IDS: tuple[str, ...] = (
    "backtestReplayTrustPage",
    "backtestReplayTruthBanner",
    "backtestReplayUnavailable",
    "backtestReplayTimeline",
    "backtestReplayDecisionJourney",
    "backtestReplayStrategyLegs",
    "backtestReplayOptionPremiums",
    "backtestReplayDataQuality",
    "backtestReplayWarnings",
    "backtestReplaySafetyContract",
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
    if up in {"TRUE", "REAL_OPTION_PREMIUM", "OK", "AVAILABLE", "COMPLETE", "SAFE"}:
        css = "pass"
    elif up in {"PARTIAL_OPTION_PREMIUM", "INDEX_PROXY", "WARNING", "LOW_DATA_QUALITY", "PARTIAL_OPTION_DATA"}:
        css = "warn"
    elif up in {"FALSE", "DATA_MISSING", "OPTION_PREMIUM_MISSING", "MISSING_REPLAY_MANIFEST", "PNL_NOT_TRUSTED", "BACKTEST_RESULT_INCOMPLETE", "CRITICAL"}:
        css = "fail"
    return f"<span class='dtjBadge {css}'>{escape(text)}</span>"


def _table(rows: list[dict[str, Any]], columns: list[tuple[str, str]], empty: str) -> str:
    head = "".join(f"<th>{escape(label)}</th>" for _, label in columns)
    if not rows:
        body = f"<tr><td colspan='{len(columns)}'>{escape(empty)}</td></tr>"
    else:
        body = "".join("<tr>" + "".join(f"<td>{_cell(row.get(key))}</td>" for key, _ in columns) + "</tr>" for row in rows[:500])
    return f"<div class='tableWrap'><table class='proTable'><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>"


def render_backtest_replay_trust_page(context: dict | None = None) -> str:
    data = context or {}
    empty = data.get("empty_state") or {"is_empty": True, "message": "No replay trust rows found.", "fake_rows": False}
    safety = data.get("safety_contract") or {
        "read_published_rows_only": True,
        "broker_kite_call": False,
        "telegram_api_call": False,
        "order_api_call": False,
        "historical_fetch_from_dashboard": False,
        "decision_recompute_from_dashboard": False,
        "fake_dummy_values": False,
    }
    timeline_cols = [("timestamp", "Time"), ("replay_time", "Replay Time"), ("candle_time", "Candle"), ("decision", "Decision"), ("status", "Status"), ("reason", "Reason"), ("source", "Source")]
    decision_cols = [("timestamp", "Time"), ("decision_id", "Decision ID"), ("status", "Status"), ("final_action", "Action"), ("selected_strategy", "Strategy"), ("primary_reject_reason", "Reason")]
    leg_cols = [("side", "Side"), ("option_type", "Type"), ("strike", "Strike"), ("entry_price", "Entry"), ("exit_price", "Exit"), ("quantity", "Qty"), ("expiry", "Expiry")]
    premium_cols = [("timestamp", "Time"), ("tradingsymbol", "Contract"), ("strike", "Strike"), ("option_type", "Type"), ("ltp", "LTP"), ("bid", "Bid"), ("ask", "Ask"), ("iv", "IV"), ("oi", "OI")]
    quality_cols = [("timestamp", "Time"), ("status", "Status"), ("quality_score", "Quality"), ("data_quality_score", "DQ"), ("manifest_status", "Manifest"), ("source", "Source")]
    warning_cols = [("warning_code", "Warning"), ("severity", "Severity"), ("message", "Message")]
    safety_rows = "".join(f"<tr><td>{escape(str(k))}</td><td>{_badge('TRUE' if v is True else 'FALSE' if v is False else str(v))}</td></tr>" for k, v in safety.items())
    unavailable_style = "" if empty.get("is_empty") or data.get("unavailable_reason") else "display:none"
    return f"""
<section id="backtestReplayTrustPage" class="decisionTruthPage backtestReplayTrustPage" data-page-id="backtestreplaytrust" data-readonly="true">
  <div class="dtjHeader"><div><div class="eyebrow">OptionEdge_AI • Review & Backtest</div><h2>Backtest Replay Pro / Replay Trust</h2><p>Read-only replay trust UX built from already-published backtest/replay/option-premium rows only.</p></div><div>{_badge(data.get('replay_truth_mode', 'DATA_MISSING'))}</div></div>

  <section id="backtestReplayTruthBanner" class="dtjHero">
    <div class="dtjHeroMain"><span class="label">Replay Truth Mode</span><strong>{_cell(data.get('replay_truth_mode'))}</strong><p>Source: {_cell(data.get('source_dataset'))} • Manifest: {_cell(data.get('replay_manifest_status'))}</p></div>
    <div class="dtjHeroGrid">
      <div><span>Symbol</span><b>{_cell(data.get('selected_symbol'))}</b></div><div><span>Date</span><b>{_cell(data.get('replay_date'))}</b></div><div><span>Quality</span><b>{_cell(data.get('data_quality_score'))}</b></div><div><span>Option Coverage</span><b>{_cell(data.get('option_data_coverage_pct'))}</b></div><div><span>Candle Coverage</span><b>{_cell(data.get('candle_coverage_pct'))}</b></div><div><span>Strategy</span><b>{_cell(data.get('selected_strategy'))}</b></div><div><span>Entry / Exit Spread</span><b>{_cell(data.get('entry_spread_value'))} / {_cell(data.get('exit_spread_value'))}</b></div><div><span>Net P&L</span><b>{_cell(data.get('net_pnl'))}</b></div>
    </div>
  </section>

  <section id="backtestReplayUnavailable" class="dtjEmptyGuidance" style="{escape(unavailable_style)}"><h3>Replay Warning: {_cell(data.get('unavailable_reason'))}</h3><p>{escape(str(empty.get('message', 'Replay trust warnings available.')))}</p><p>No fake trades, option prices or P&L are generated.</p></section>
  <section id="backtestReplayTimeline" class="dtjPanel"><h3>Replay Timeline</h3>{_table(data.get('replay_timeline_rows') or [], timeline_cols, 'No replay timeline rows are available.')}</section>
  <section id="backtestReplayDecisionJourney" class="dtjPanel"><h3>Decision Journey</h3>{_table(data.get('decision_journey_rows') or [], decision_cols, 'No decision journey rows are available.')}</section>
  <section id="backtestReplayStrategyLegs" class="dtjPanel"><h3>Strategy Legs</h3>{_table(data.get('strategy_leg_rows') or [], leg_cols, 'No published strategy leg replay rows are available.')}</section>
  <section id="backtestReplayOptionPremiums" class="dtjPanel"><h3>Option Premium Replay Rows</h3>{_table(data.get('option_premium_rows') or [], premium_cols, 'No option premium replay rows are available.')}</section>
  <section id="backtestReplayDataQuality" class="dtjPanel"><h3>Data Quality / Manifest</h3>{_table(data.get('data_quality_rows') or [], quality_cols, 'No data quality rows are available.')}</section>
  <section id="backtestReplayWarnings" class="dtjPanel"><h3>Trust Warnings</h3>{_table(data.get('trust_warning_rows') or [], warning_cols, 'No trust warnings.')}</section>
  <section id="backtestReplaySafetyContract" class="dtjPanel"><h3>Safety Contract</h3><p class="muted">No broker/Kite/Telegram/order API from this page. No historical fetch. No live decision recompute.</p><div class="tableWrap"><table class="proTable"><thead><tr><th>Contract</th><th>Value</th></tr></thead><tbody>{safety_rows}</tbody></table></div></section>
</section>
"""
