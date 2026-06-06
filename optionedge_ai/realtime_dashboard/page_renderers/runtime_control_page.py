"""Registry-backed Runtime Control Panel renderer.

Static/snapshot-driven HTML only. This renderer does not call broker/Kite,
Telegram, runtime launchers, order APIs or the DecisionPipeline.
"""
from __future__ import annotations

from html import escape
from typing import Any

from optionedge_ai.realtime_dashboard.auth.runtime_control import SHUTDOWN_STAGE_ORDER, RuntimeLifecycleStatusModel, runtime_control_payload

RUNTIME_CONTROL_SECTION_IDS: tuple[str, ...] = (
    "runtimeControlPage",
    "runtimeControlSummaryCards",
    "runtimeLifecycleTimeline",
    "runtimeShutdownChecklist",
    "runtimeSafetyContractPanel",
    "runtimeAuditTable",
    "runtimeEmptyState",
)


def _badge(value: Any) -> str:
    text = str(value or "UNKNOWN")
    upper = text.upper()
    css = "info"
    if upper in {"RUNNING", "READY", "STOPPED", "OK", "YES", "TRUE", "GRACEFUL_STOPPED", "PAPER"}:
        css = "pass"
    if upper in {"STOPPING", "DRY_RUN_ONLY", "PENDING", "WARN", "ONLY_IF_GRACEFUL_FAILS"}:
        css = "warn"
    if upper in {"FAILED", "FORBIDDEN", "DENIED", "NO", "FALSE", "FORCE_STOP_REQUIRED", "STOP_FAILED"}:
        css = "fail"
    return f"<span class='badge {css}'>{escape(text)}</span>"


def _cell(value: Any) -> str:
    if value in (None, "", []):
        return "—"
    if isinstance(value, bool):
        return _badge("YES" if value else "NO")
    if isinstance(value, list):
        return escape(", ".join(str(v) for v in value)) or "—"
    return escape(str(value))


def _summary_card(title: str, value: Any, detail: str = "") -> str:
    rendered = _badge(value) if isinstance(value, bool) or str(value).upper() in {"RUNNING", "READY", "STOPPED", "FAILED", "NOT_BOUND", "DRY_RUN_ONLY", "PAPER", "LIVE"} else _cell(value)
    return (
        "<div class='dtjPanel runtimeMetricCard'>"
        f"<div class='muted'>{escape(title)}</div>"
        f"<div class='runtimeMetricValue'>{rendered}</div>"
        f"<div class='tiny'>{escape(detail)}</div>"
        "</div>"
    )


def render_runtime_control_page(context: dict | None = None) -> str:
    data = context or {}
    runtime = data.get("runtime") or {}
    if isinstance(runtime, RuntimeLifecycleStatusModel):
        runtime = runtime.to_dict()
    shutdown_stages = data.get("shutdown_stages") or [{"stage": s.value, "state": "NOT_APPLICABLE"} for s in SHUTDOWN_STAGE_ORDER]
    audit_rows = data.get("audit_rows") or []
    warnings = data.get("warnings") or []
    safety_contract = data.get("safety_contract") or {
        "broker_order_call": False,
        "kite_call": False,
        "telegram_api_call": False,
        "raw_main_py_launched": False,
        "decision_recompute_from_dashboard": False,
    }
    status = str(runtime.get("status") or "NOT_BOUND")
    bound = bool(runtime.get("runtime_bound"))
    empty_html = ""
    if not bound:
        empty_html = (
            "<section id='runtimeEmptyState' class='dtjEmptyGuidance'>"
            "<h3>No Runtime Bound</h3>"
            "<p>No runtime session is currently bound to this dashboard session. This is safe when runtime binding is disabled or when the old developer flow is being used.</p>"
            "<ul>"
            "<li>Start/stop from this page is policy-gated.</li>"
            "<li>The panel does not launch raw main.py.</li>"
            "<li>No broker/Kite/Telegram/order call is made from this page.</li>"
            "</ul>"
            "</section>"
        )
    stage_rows = "".join(
        "<tr>"
        f"<td>{escape(str(row.get('stage', '')))}</td>"
        f"<td>{_badge(row.get('state', ''))}</td>"
        "</tr>"
        for row in shutdown_stages
    )
    audit_html = "".join(
        "<tr>"
        f"<td>{escape(str(row.get('event_time', row.get('logged_at', ''))))}</td>"
        f"<td>{escape(str(row.get('event_type', '')))}</td>"
        f"<td>{escape(str(row.get('username', '')))}</td>"
        f"<td>{escape(str(row.get('role', '')))}</td>"
        f"<td>{escape(str(row.get('runtime_session_id', '')))}</td>"
        f"<td>{_badge(row.get('status', row.get('runtime_status', '')))}</td>"
        f"<td>{escape(str(row.get('detail', row.get('cleanup_status', ''))))}</td>"
        "</tr>"
        for row in audit_rows[:50]
    ) or "<tr><td colspan='7'>No runtime control audit rows found yet.</td></tr>"
    contract_rows = "".join(
        "<tr>"
        f"<td>{escape(str(key))}</td>"
        f"<td>{_badge('FALSE' if value is False else 'TRUE')}</td>"
        "</tr>"
        for key, value in safety_contract.items()
    )
    warning_html = "".join(f"<span class='dtjModeBadge warn'>{escape(str(w))}</span>" for w in warnings)
    return f"""
<section id="runtimeControlPage" class="decisionTruthPage runtimeControlPage" data-page-id="runtimecontrol" data-readonly="true">
  <div class="dtjHeader">
    <div>
      <div class="dtjBrand">OptionEdge_AI Runtime Control Panel</div>
      <h2>Runtime Control Panel</h2>
      <p>Authenticated runtime visibility, session binding, graceful shutdown tracking and safety contract. Read-only unless role and policy allow stop action.</p>
    </div>
    <div class="dtjReadOnlyPill">No raw main.py launch • No broker/Kite/Telegram call • No order API</div>
  </div>
  <section id="runtimeControlSummaryCards" class="dtjActionBanner runtimeSummaryGrid">
    {_summary_card('Auth Session', 'VALID' if data.get('auth_session_valid') else 'DEVELOPER_COMPAT', 'Protected auth context when enabled')}
    {_summary_card('Runtime Bound', bool(bound), _cell(runtime.get('runtime_session_id')))}
    {_summary_card('Runtime Status', status, _cell(runtime.get('safety_message')))}
    {_summary_card('Trading Mode', runtime.get('trading_mode') or '—', 'NIFTY/BANKNIFTY scope only')}
    {_summary_card('Runtime Policy', runtime.get('runtime_policy') or 'disabled', 'Policy-gated startup')}
    {_summary_card('Cleanup Status', runtime.get('cleanup_status') or 'NOT_BOUND', _cell(runtime.get('stop_reason')))}
  </section>
  {empty_html}
  <div class="dtjMainGrid runtimeControlGrid">
    <section class="dtjPanel" id="runtimeLifecycleTimeline">
      <h3>Lifecycle Status</h3>
      <div class="tableWrap"><table class="proTable"><tbody>
        <tr><th>Runtime Session ID</th><td>{_cell(runtime.get('runtime_session_id'))}</td></tr>
        <tr><th>Auth Session ID</th><td>{_cell(runtime.get('auth_session_id'))}</td></tr>
        <tr><th>Username</th><td>{_cell(runtime.get('username'))}</td></tr>
        <tr><th>Role</th><td>{_cell(runtime.get('role'))}</td></tr>
        <tr><th>Status</th><td>{_badge(status)}</td></tr>
        <tr><th>Selected Symbols</th><td>{_cell(runtime.get('selected_symbols'))}</td></tr>
        <tr><th>Started At</th><td>{_cell(runtime.get('started_at'))}</td></tr>
        <tr><th>Stopped At</th><td>{_cell(runtime.get('stopped_at'))}</td></tr>
        <tr><th>Developer Flow Preserved</th><td>{_badge('TRUE' if runtime.get('developer_flow_preserved') else 'FALSE')}</td></tr>
        <tr><th>Raw main.py launched</th><td>{_badge('FALSE' if not runtime.get('raw_main_py_launched') else 'TRUE')}</td></tr>
      </tbody></table></div>
    </section>
    <section class="dtjPanel" id="runtimeShutdownChecklist">
      <h3>Graceful Shutdown Checklist</h3>
      <div class="tableWrap"><table class="proTable"><thead><tr><th>Stage</th><th>Status</th></tr></thead><tbody>{stage_rows}</tbody></table></div>
    </section>
    <section class="dtjPanel" id="runtimeSafetyContractPanel">
      <h3>Safety Contract</h3>
      <p class="muted">Runtime Control Panel cannot recompute decisions, call broker/Kite/Telegram APIs, place orders, or launch raw entry points.</p>
      <div class="runtimeWarningList">{warning_html}</div>
      <div class="tableWrap"><table class="proTable"><thead><tr><th>Contract</th><th>Value</th></tr></thead><tbody>{contract_rows}</tbody></table></div>
    </section>
  </div>
  <section class="dtjPanel" id="runtimeAuditTable">
    <h3>Runtime Audit Table</h3>
    <div class="tableWrap"><table class="proTable"><thead><tr><th>Event Time</th><th>Event</th><th>User</th><th>Role</th><th>Runtime Session</th><th>Status</th><th>Detail</th></tr></thead><tbody>{audit_html}</tbody></table></div>
  </section>
</section>
"""
