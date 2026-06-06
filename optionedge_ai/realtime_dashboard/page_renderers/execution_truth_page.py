"""Registry-backed Execution Truth / Order Blotter renderer.

Static dashboard shell only. It renders supplied execution truth payloads and
empty states. It does not call broker/Kite/Telegram/order APIs and does not
recompute decisions.
"""
from __future__ import annotations

from html import escape
from typing import Any

EXECUTION_TRUTH_SECTION_IDS: tuple[str, ...] = (
    "executionTruthPage",
    "executionTruthSummary",
    "executionTruthRisks",
    "executionTruthLifecycleTable",
    "executionTruthFillTable",
    "executionTruthProtectionTable",
    "executionTruthBrokerSyncTable",
    "executionTruthSlippageTable",
    "executionTruthEmptyState",
    "executionTruthSafetyContract",
)


def _badge(value: Any) -> str:
    text = str(value or "UNKNOWN")
    upper = text.upper()
    css = "info"
    if upper in {"EXECUTION_SAFE", "FULL_FILL", "PROTECTION_VERIFIED", "SYNCED", "TRUE", "YES", "OK", "SLIPPAGE_OK", "SAFE"}:
        css = "pass"
    elif upper in {"EXECUTION_PARTIAL", "EXECUTION_UNKNOWN", "EXECUTION_STALE", "UNKNOWN", "PENDING", "PARTIAL_FILL", "SLIPPAGE_WARN", "NO_EXECUTION_ROWS"}:
        css = "warn"
    elif upper.startswith("UNSAFE") or upper in {"EXECUTION_FAILED", "REJECTED", "CANCELLED", "PROTECTION_MISSING", "FILL_UNVERIFIED", "BROKER_DESYNC", "POSITION_MISMATCH", "SLIPPAGE_BREACH"}:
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
        "<section class='dtjPanel executionTruthCard'>"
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


def render_execution_truth_page(context: dict | None = None) -> str:
    data = context or {}
    summary = data.get("summary") or {}
    rows = data.get("order_lifecycle") or []
    risks = data.get("open_execution_risks") or []
    fill_rows = data.get("fill_verification") or []
    protection_rows = data.get("protection_verification") or []
    broker_rows = data.get("broker_sync") or []
    slippage_rows = data.get("slippage") or []
    empty = data.get("empty_state") or {"is_empty": not bool(rows), "message": "No published execution rows yet.", "fake_zeros": False}
    safety = data.get("safety_contract") or {
        "read_published_rows_only": True,
        "broker_kite_call": False,
        "telegram_api_call": False,
        "order_api_call": False,
        "decision_recompute_from_dashboard": False,
        "dashboard_order_submit": False,
        "fake_dummy_values": False,
    }
    empty_style = "" if empty.get("is_empty") else "display:none"
    lifecycle_columns = [
        ("trade_id", "Trade ID"), ("order_id", "Order ID"), ("broker_order_id", "Broker Order ID"),
        ("symbol", "Symbol"), ("strategy", "Strategy"), ("mode", "Mode"), ("order_state", "Order State"),
        ("expected_price", "Expected Price"), ("average_fill_price", "Avg Fill"), ("filled_quantity", "Filled Qty"),
        ("remaining_quantity", "Remaining Qty"), ("execution_truth_status", "Execution Truth"),
        ("unsafe_reason", "Unsafe Reason"), ("next_action", "Next Action"),
    ]
    verification_columns = [
        ("trade_id", "Trade ID"), ("order_id", "Order ID"), ("symbol", "Symbol"),
        ("fill_verified", "Fill Verified"), ("protection_status", "Protection"), ("sl_verified", "SL Verified"),
        ("target_verified", "Target Verified"), ("execution_truth_status", "Truth"), ("next_action", "Next Action"),
    ]
    broker_columns = [
        ("trade_id", "Trade ID"), ("order_id", "Order ID"), ("symbol", "Symbol"),
        ("broker_position_synced", "Broker Synced"), ("position_mismatch_status", "Position Mismatch"),
        ("execution_truth_status", "Truth"), ("unsafe_reason", "Reason"),
    ]
    slippage_columns = [
        ("trade_id", "Trade ID"), ("order_id", "Order ID"), ("symbol", "Symbol"),
        ("expected_price", "Expected Price"), ("average_fill_price", "Avg Fill"),
        ("expected_slippage", "Expected Slippage"), ("actual_slippage", "Actual Slippage"),
        ("slippage_status", "Slippage Status"),
    ]
    safety_rows = "".join(
        "<tr>" + f"<td>{escape(str(k))}</td><td>{_badge('TRUE' if v is True else 'FALSE' if v is False else str(v))}</td>" + "</tr>"
        for k, v in safety.items()
    )
    return f"""
<section id="executionTruthPage" class="decisionTruthPage executionTruthPage" data-page-id="executiontruth" data-readonly="true">
  <div class="dtjHeader executionTruthHeader">
    <div>
      <div class="dtjBrand">OptionEdge_AI • Execution Truth / Order Blotter</div>
      <h2>Execution Truth / Order Blotter</h2>
      <p>Institutional order lifecycle visibility built from already-published execution, lifecycle, reconciliation and position rows. Drill down to <a href="#positionrisk">Position Risk Monitor</a> for payoff, Greeks and active-position risk.</p>
    </div>
    <div class="dtjReadOnlyPill">Selected Symbol: {_cell(data.get('selected_symbol', 'ALL'))}</div>
  </div>

  <section id="executionTruthSummary" class="cockpitCardGrid executionTruthSummary">
    {_summary_card('Execution Safety Status', data.get('safety_status', 'EXECUTION_UNKNOWN'), 'Overall truth from lifecycle/protection/fill/broker sync.')}
    {_summary_card('Planned / Submitted', f"{summary.get('planned_count', 0)} / {summary.get('submitted_count', 0)}", 'Planned and submitted lifecycle rows.')}
    {_summary_card('Filled / Partial', f"{summary.get('fill_count', 0)} / {summary.get('partial_execution_count', 0)}", 'Full and partial fill visibility.')}
    {_summary_card('Rejected / Cancelled', f"{summary.get('reject_count', 0)} / {summary.get('cancel_count', 0)}", 'Failed/cancelled execution count.')}
    {_summary_card('Unsafe Executions', summary.get('unsafe_execution_count', 0), 'Fill/protection/broker/position unsafe rows.')}
  </section>

  <section id="executionTruthEmptyState" class="dtjEmptyGuidance executionTruthEmptyState" style="{escape(empty_style)}">
    <h3>Safe Empty State: {_cell(empty.get('safe_state', 'NO_EXECUTION_ROWS'))}</h3>
    <p>{escape(str(empty.get('message', 'No published execution/order lifecycle rows found.')))}</p>
    <ul><li>{escape(str(empty.get('how_generated', 'Rows appear after execution planning/submission/fill/reconciliation stages.')))}</li><li>No fake zeros are shown: {_badge(str(empty.get('fake_zeros', False)).upper())}</li></ul>
  </section>

  <section id="executionTruthRisks" class="dtjPanel executionTruthRisks">
    <h3>Open Execution Risks</h3>
    {_table(risks, lifecycle_columns, 'No unsafe execution rows in the selected published payload.')}
  </section>

  <section id="executionTruthLifecycleTable" class="dtjPanel executionTruthLifecycleTable">
    <h3>Order Lifecycle Table</h3>
    {_table(rows, lifecycle_columns, 'No order lifecycle rows found for selected filters.')}
  </section>

  <section id="executionTruthFillTable" class="dtjPanel executionTruthFillTable">
    <h3>Fill Verification Table</h3>
    {_table(fill_rows, verification_columns, 'No fill verification rows found yet.')}
  </section>

  <section id="executionTruthProtectionTable" class="dtjPanel executionTruthProtectionTable">
    <h3>Protection Verification Table</h3>
    {_table(protection_rows, verification_columns, 'No SL/target/protection verification rows found yet.')}
  </section>

  <section id="executionTruthBrokerSyncTable" class="dtjPanel executionTruthBrokerSyncTable">
    <h3>Broker Sync Table</h3>
    {_table(broker_rows, broker_columns, 'No broker sync / reconciliation rows found yet.')}
  </section>

  <section id="executionTruthSlippageTable" class="dtjPanel executionTruthSlippageTable">
    <h3>Slippage Table</h3>
    {_table(slippage_rows, slippage_columns, 'No slippage rows found yet.')}
  </section>

  <section id="executionTruthSafetyContract" class="dtjPanel executionTruthSafetyContract">
    <h3>Safety Contract</h3>
    <p class="muted">No broker/Kite/Telegram/order API from this page. No decision recompute. Read-only published rows only.</p>
    <div class="tableWrap"><table class="proTable"><thead><tr><th>Contract</th><th>Value</th></tr></thead><tbody>{safety_rows}</tbody></table></div>
  </section>
</section>
"""
