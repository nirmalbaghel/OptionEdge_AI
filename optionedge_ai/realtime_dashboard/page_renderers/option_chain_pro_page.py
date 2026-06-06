"""Registry-backed Option Chain Pro renderer.

Static/read-only shell only. It uses the supplied OptionChainProDataContract and
never calls broker/Kite/Telegram/order APIs or recomputes strategy decisions.
"""
from __future__ import annotations

from html import escape
from typing import Any

OPTION_CHAIN_PRO_SECTION_IDS: tuple[str, ...] = (
    "optionChainProPage",
    "optionChainProTruthBanner",
    "optionChainProSummary",
    "optionChainProLadder",
    "optionChainProTopOi",
    "optionChainProTopOiChange",
    "optionChainProLiquidity",
    "optionChainProWarnings",
    "optionChainProEmptyState",
    "optionChainProSafetyContract",
)


def _cell(value: Any) -> str:
    if value in (None, "", []):
        return "—"
    if isinstance(value, bool):
        return _badge("TRUE" if value else "FALSE")
    if isinstance(value, float):
        return escape(str(round(value, 4)))
    if isinstance(value, list):
        return escape(", ".join(str(v) for v in value)) or "—"
    return escape(str(value))


def _badge(value: Any) -> str:
    text = str(value or "UNKNOWN")
    up = text.upper()
    css = "info"
    if up in {"TRADEABLE", "FRESH", "OK", "SAFE", "COMPLETE", "TRUE", "PASS", "DATA_AVAILABLE"}:
        css = "pass"
    elif up in {"WATCH", "PARTIAL_DATA", "PARTIAL", "LOW_VOLUME", "LOW_DEPTH", "UNKNOWN", "DATA_MISSING"}:
        css = "warn"
    elif up in {"WIDE_SPREAD", "STALE_QUOTE", "MISSING_BID_ASK", "UNSAFE_DATA", "DATA_UNSAFE", "FALSE"}:
        css = "fail"
    return f"<span class='oe-chain-badge oe-chain-{css}'>{escape(text)}</span>"


def _table(rows: list[dict[str, Any]], columns: list[tuple[str, str]], empty: str, table_class: str = "") -> str:
    if not rows:
        body = f"<tr><td colspan='{len(columns)}'>{escape(empty)}</td></tr>"
    else:
        body = "".join("<tr>" + "".join(f"<td>{_cell(row.get(key))}</td>" for key, _ in columns) + "</tr>" for row in rows[:500])
    head = "".join(f"<th>{escape(label)}</th>" for _, label in columns)
    return f"<div class='oe-chain-table-wrap'><table class='oe-chain-table {escape(table_class)}'><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>"


def render_option_chain_pro_page(context: dict | None = None) -> str:
    data = context or {}
    rows = data.get("rows") or []
    summary = data.get("summary") or {}
    liquidity = data.get("liquidity_summary") or {}
    empty = data.get("empty_state") or {"is_empty": not bool(rows), "message": "No published option-chain rows yet.", "fake_rows": False}
    warnings = data.get("rejection_warnings") or []
    safety = data.get("safety_contract") or {
        "read_published_rows_only": True,
        "broker_kite_call": False,
        "telegram_api_call": False,
        "order_api_call": False,
        "decision_recompute_from_dashboard": False,
        "fake_dummy_values": False,
    }
    empty_style = "" if empty.get("is_empty") else "display:none"
    ladder_cols = [
        ("strike", "Strike"), ("atm_marker", "ATM"),
        ("ce_ltp", "CE LTP"), ("ce_bid", "CE Bid"), ("ce_ask", "CE Ask"), ("ce_bid_qty", "CE Bid Qty"), ("ce_ask_qty", "CE Ask Qty"), ("ce_volume", "CE Vol"), ("ce_oi", "CE OI"), ("ce_oi_change", "CE OI Chg"), ("ce_iv", "CE IV"), ("ce_delta", "CE Δ"), ("ce_gamma", "CE Γ"), ("ce_theta", "CE Θ"), ("ce_vega", "CE Vega"), ("ce_spread_pct", "CE Spread %"), ("ce_liquidity_score", "CE Liq"),
        ("pe_ltp", "PE LTP"), ("pe_bid", "PE Bid"), ("pe_ask", "PE Ask"), ("pe_bid_qty", "PE Bid Qty"), ("pe_ask_qty", "PE Ask Qty"), ("pe_volume", "PE Vol"), ("pe_oi", "PE OI"), ("pe_oi_change", "PE OI Chg"), ("pe_iv", "PE IV"), ("pe_delta", "PE Δ"), ("pe_gamma", "PE Γ"), ("pe_theta", "PE Θ"), ("pe_vega", "PE Vega"), ("pe_spread_pct", "PE Spread %"), ("pe_liquidity_score", "PE Liq"),
        ("row_data_status", "Data"), ("tradeability_status", "Tradeability"), ("rejection_reason", "Reason"),
    ]
    top_cols = [("strike", "Strike"), ("atm_marker", "ATM"), ("ce_oi", "CE OI"), ("pe_oi", "PE OI"), ("tradeability_status", "Tradeability"), ("rejection_reason", "Reason")]
    change_cols = [("strike", "Strike"), ("ce_oi_change", "CE OI Chg"), ("pe_oi_change", "PE OI Chg"), ("ce_liquidity_score", "CE Liq"), ("pe_liquidity_score", "PE Liq"), ("tradeability_status", "Tradeability")]
    safety_rows = "".join(f"<tr><td>{escape(str(k))}</td><td>{_badge('TRUE' if v is True else 'FALSE' if v is False else str(v))}</td></tr>" for k, v in safety.items())
    warning_rows = "".join(f"<li>{escape(str(w))}</li>" for w in warnings[:30]) or "<li>No rejection warnings published.</li>"
    expiry_text = ", ".join(str(x) for x in (data.get("available_expiries") or [])) or "No published expiries"
    return f"""
<section id="optionChainProPage" class="oe-chain-page" data-page-id="optionchainpro" data-readonly="true">
  <div class="oe-chain-header">
    <div>
      <div class="oe-chain-brand">OptionEdge_AI • Options Intelligence</div>
      <h2>Option Chain Pro</h2>
      <p>Read-only unified-truth-backed CE/PE ladder with bid/ask, OI, IV, Greeks, freshness, liquidity and tradeability warnings.</p>
    </div>
    <div class="oe-chain-chip">Selected Symbol: {_cell(data.get('selected_symbol', 'ALL'))}</div>
  </div>

  <section id="optionChainProTruthBanner" class="oe-chain-banner">
    <div><span>Data Truth</span>{_badge(data.get('data_truth_status', 'UNKNOWN'))}</div>
    <div><span>Freshness</span>{_badge(data.get('freshness_status', 'UNKNOWN'))}</div>
    <div><span>Expiry</span><strong>{_cell(data.get('selected_expiry'))}</strong></div>
    <div><span>Underlying LTP</span><strong>{_cell(data.get('underlying_ltp'))}</strong></div>
    <div><span>ATM</span><strong>{_cell(data.get('atm_strike'))}</strong></div>
  </section>

  <section id="optionChainProSummary" class="oe-chain-grid">
    <article class="oe-chain-card"><h3>Rows</h3><strong>{_cell(summary.get('row_count', len(rows)))}</strong><p>Published option-chain rows.</p></article>
    <article class="oe-chain-card"><h3>Tradeable</h3><strong>{_cell(summary.get('tradeable_rows'))}</strong><p>Rows passing spread/depth/volume checks.</p></article>
    <article class="oe-chain-card"><h3>PCR</h3><strong>{_cell(data.get('pcr'))}</strong><p>Put/Call OI ratio from published rows.</p></article>
    <article class="oe-chain-card"><h3>Liquidity</h3><strong>{_cell(liquidity.get('average_liquidity_score'))}</strong><p>Average CE/PE liquidity score.</p></article>
  </section>

  <section class="oe-chain-panel"><h3>Expiry Metadata</h3><p>{escape(expiry_text)}</p><p class="oe-chain-muted">Partial warning: {_cell(data.get('partial_chain_warning'))}</p></section>
  <section id="optionChainProEmptyState" class="oe-chain-empty" style="{escape(empty_style)}"><strong>Safe empty state:</strong> {escape(str(empty.get('message')))} No fake option-chain rows are generated.</section>

  <section id="optionChainProLadder" class="oe-chain-panel"><h3>CE / PE Ladder</h3>{_table(rows, ladder_cols, 'No published option-chain rows for selected filters.', 'oe-chain-ladder')}</section>
  <section class="oe-chain-two-col">
    <div id="optionChainProTopOi" class="oe-chain-panel"><h3>Top OI</h3>{_table(data.get('top_oi') or [], top_cols, 'No Top OI rows yet.')}</div>
    <div id="optionChainProTopOiChange" class="oe-chain-panel"><h3>Top OI Change</h3>{_table(data.get('top_oi_change') or [], change_cols, 'No Top OI Change rows yet.')}</div>
  </section>
  <section id="optionChainProLiquidity" class="oe-chain-panel"><h3>PCR / Liquidity Summary</h3>{_table([liquidity], [('average_liquidity_score','Avg Liquidity'), ('tradeable_rows','Tradeable Rows'), ('unsafe_rows','Unsafe Rows')], 'No liquidity summary yet.')}</section>
  <section id="optionChainProWarnings" class="oe-chain-panel"><h3>Tradeability Warnings</h3><ul>{warning_rows}</ul></section>
  <section id="optionChainProSafetyContract" class="oe-chain-panel"><h3>Read-Only Safety Contract</h3><div class='oe-chain-table-wrap'><table class='oe-chain-table'><thead><tr><th>Rule</th><th>Status</th></tr></thead><tbody>{safety_rows}</tbody></table></div></section>
</section>
"""
