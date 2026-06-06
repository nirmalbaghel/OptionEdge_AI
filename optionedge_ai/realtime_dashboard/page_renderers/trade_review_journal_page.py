"""Registry-backed Trade Review Journal renderer.

Static/read-only UX. It renders a supplied TradeReviewJournalDataContract and
never calls broker/Kite/Telegram/order APIs, fetches historical data or
recomputes decisions.
"""
from __future__ import annotations

from html import escape
from typing import Any

TRADE_REVIEW_JOURNAL_SECTION_IDS: tuple[str, ...] = (
    "tradeReviewJournalPage",
    "tradeReviewSummary",
    "tradeReviewBookedClosed",
    "tradeReviewOpenUnrealized",
    "tradeReviewLossReasons",
    "tradeReviewImprovementActions",
    "tradeReviewExecutionIssues",
    "tradeReviewPremiumDecay",
    "tradeReviewExitQuality",
    "tradeReviewStrategyQuality",
    "tradeReviewReplayTruth",
    "tradeReviewSafetyContract",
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
    if up in {"TRUE", "BOOKED_CLOSED", "NO_CHANGE_REQUIRED", "PUBLISHED_TRADE_REVIEW_ROWS", "SAFE", "SYNCED", "VERIFIED"}:
        css = "pass"
    elif up in {"OPEN_UNREALIZED", "WAIT_FOR_PULLBACK", "REVIEW_MANUALLY", "REDUCE_SIZE", "UNKNOWN", "DATA_QUALITY"}:
        css = "warn"
    elif up in {"FALSE", "PREMIUM_DECAY", "IV_CRUSH", "WIDE_SPREAD_SLIPPAGE", "PROTECTION_MISSING", "FILL_UNVERIFIED", "BROKER_DESYNC", "BLOCK_SAME_DAY_EXPIRY", "FORCE_SPREAD_VALUE_SL", "DATA_MISSING"}:
        css = "fail"
    return f"<span class='dtjBadge {css}'>{escape(text)}</span>"


def _table(rows: list[dict[str, Any]], columns: list[tuple[str, str]], empty: str) -> str:
    head = "".join(f"<th>{escape(label)}</th>" for _, label in columns)
    if not rows:
        body = f"<tr><td colspan='{len(columns)}'>{escape(empty)}</td></tr>"
    else:
        body = "".join("<tr>" + "".join(f"<td>{_cell(row.get(key))}</td>" for key, _ in columns) + "</tr>" for row in rows[:500])
    return f"<div class='tableWrap'><table class='proTable'><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>"


def render_trade_review_journal_page(context: dict | None = None) -> str:
    data = context or {}
    summary = data.get("summary") or {}
    empty = data.get("empty_state") or {"is_empty": True, "message": "No trade review rows found.", "fake_rows": False}
    safety = data.get("safety_contract") or {
        "read_published_rows_only": True,
        "broker_kite_call": False,
        "telegram_api_call": False,
        "order_api_call": False,
        "historical_fetch_from_dashboard": False,
        "decision_recompute_from_dashboard": False,
        "fake_dummy_values": False,
    }
    review_cols = [
        ("trade_id", "Trade ID"), ("symbol", "Symbol"), ("strategy", "Strategy"), ("pnl_state", "P&L State"),
        ("entry_time", "Entry"), ("exit_time", "Exit"), ("entry_price_or_spread", "Entry Spread"),
        ("exit_price_or_spread", "Exit Spread"), ("net_pnl", "Net P&L"), ("primary_loss_reason", "Loss Reason"),
        ("improvement_action", "Action"), ("next_time_rule", "Next Time Rule"),
    ]
    loss_cols = [("classification", "Loss Reason"), ("count", "Count"), ("example_trade_id", "Example Trade")]
    action_cols = [("classification", "Improvement Action"), ("count", "Count"), ("example_trade_id", "Example Trade")]
    exec_cols = [("trade_id", "Trade ID"), ("execution_quality", "Execution"), ("slippage_status", "Slippage"), ("protection_status", "Protection"), ("fill_verified", "Fill Verified"), ("broker_synced", "Broker Synced"), ("primary_loss_reason", "Reason")]
    premium_cols = [("trade_id", "Trade ID"), ("strategy", "Strategy"), ("option_premium_decay_status", "Premium Decay"), ("theta_risk_status", "Theta"), ("iv_crush_status", "IV Crush"), ("primary_loss_reason", "Reason"), ("improvement_action", "Action")]
    exit_cols = [("trade_id", "Trade ID"), ("exit_time", "Exit Time"), ("exit_quality", "Exit Quality"), ("exit_price_or_spread", "Exit Spread"), ("primary_loss_reason", "Reason"), ("next_time_rule", "Next Rule")]
    strategy_cols = [("trade_id", "Trade ID"), ("strategy", "Strategy"), ("entry_quality", "Entry Quality"), ("rr_planned", "RR Planned"), ("rr_actual", "RR Actual"), ("primary_loss_reason", "Loss Reason")]
    replay_cols = [("warning_code", "Warning"), ("severity", "Severity"), ("message", "Message"), ("replay_truth_mode", "Replay Truth")]
    safety_rows = "".join(f"<tr><td>{escape(str(k))}</td><td>{_badge('TRUE' if v is True else 'FALSE' if v is False else str(v))}</td></tr>" for k, v in safety.items())
    return f"""
<section id="tradeReviewJournalPage" class="decisionTruthPage tradeReviewJournalPage" data-page-id="tradereviewjournal" data-readonly="true">
  <div class="dtjHeader"><div><div class="eyebrow">OptionEdge_AI • Review & Backtest</div><h2>Trade Review Journal</h2><p>Post-trade review, booked/unrealized P&L separation, loss reason analytics and improvement actions from published evidence only.</p></div><div>{_badge(data.get('data_truth_status', 'DATA_MISSING'))}</div></div>

  <section id="tradeReviewSummary" class="dtjHero">
    <div class="dtjHeroMain"><span class="label">Review Summary</span><strong>{_cell(summary.get('total_review_rows'))} rows</strong><p>{escape(str(empty.get('message', 'Trade review rows available.')))}</p></div>
    <div class="dtjHeroGrid">
      <div><span>Symbol</span><b>{_cell(data.get('selected_symbol'))}</b></div><div><span>Mode</span><b>{_cell(data.get('mode'))}</b></div><div><span>Booked Closed</span><b>{_cell(summary.get('booked_closed_count'))}</b></div><div><span>Open Unrealized</span><b>{_cell(summary.get('open_unrealized_count'))}</b></div><div><span>Net Booked P&L</span><b>{_cell(summary.get('net_booked_pnl'))}</b></div><div><span>Open Unrealized P&L</span><b>{_cell(summary.get('open_unrealized_pnl'))}</b></div><div><span>Top Loss Reason</span><b>{_badge(summary.get('top_loss_reason'))}</b></div><div><span>Top Action</span><b>{_badge(summary.get('top_improvement_action'))}</b></div>
    </div>
  </section>

  <section id="tradeReviewBookedClosed" class="dtjPanel"><h3>Booked / Closed Trade Review</h3>{_table(data.get('booked_closed_rows') or [], review_cols, 'No booked/closed trade rows are available.')}</section>
  <section id="tradeReviewOpenUnrealized" class="dtjPanel"><h3>Open / Unrealized Trade Review</h3>{_table(data.get('open_unrealized_rows') or [], review_cols, 'No open/unrealized trade rows are available.')}</section>
  <section id="tradeReviewLossReasons" class="dtjPanel"><h3>Loss Reason Analytics</h3>{_table(data.get('loss_reason_rows') or [], loss_cols, 'No loss reason rows are available.')}</section>
  <section id="tradeReviewImprovementActions" class="dtjPanel"><h3>Improvement Actions</h3>{_table(data.get('improvement_action_rows') or [], action_cols, 'No improvement action rows are available.')}</section>
  <section id="tradeReviewExecutionIssues" class="dtjPanel"><h3>Execution Issues</h3>{_table(data.get('execution_issue_rows') or [], exec_cols, 'No execution issue rows are available.')}</section>
  <section id="tradeReviewPremiumDecay" class="dtjPanel"><h3>Premium Decay / IV Crush</h3>{_table(data.get('premium_decay_rows') or [], premium_cols, 'No premium decay or IV crush rows are available.')}</section>
  <section id="tradeReviewExitQuality" class="dtjPanel"><h3>Exit Quality</h3>{_table(data.get('exit_quality_rows') or [], exit_cols, 'No exit quality rows are available.')}</section>
  <section id="tradeReviewStrategyQuality" class="dtjPanel"><h3>Strategy Quality</h3>{_table(data.get('strategy_quality_rows') or [], strategy_cols, 'No strategy quality rows are available.')}</section>
  <section id="tradeReviewReplayTruth" class="dtjPanel"><h3>Replay Trust Reference</h3>{_table(data.get('replay_truth_rows') or [], replay_cols, 'No replay trust reference rows are available.')}</section>
  <section id="tradeReviewSafetyContract" class="dtjPanel"><h3>Safety Contract</h3><p class="muted">No broker/Kite/Telegram/order/historical fetch from this page. No live decision recompute.</p><div class="tableWrap"><table class="proTable"><thead><tr><th>Contract</th><th>Value</th></tr></thead><tbody>{safety_rows}</tbody></table></div></section>
</section>
"""
