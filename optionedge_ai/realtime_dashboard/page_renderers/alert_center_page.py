"""Registry-backed Alert Center renderer.

Static/read-only UX. It renders AlertCenterDataContract data and never calls
broker/Kite/Telegram/order APIs, sends Telegram, fetches historical data, or
recomputes decisions.
"""
from __future__ import annotations

from html import escape
from typing import Any

ALERT_CENTER_SECTION_IDS: tuple[str, ...] = (
    "alertCenterPage", "alertCenterSummary", "alertCenterCritical", "alertCenterSiren",
    "alertCenterTelegram", "alertCenterSuppressed", "alertCenterMuted", "alertCenterPolicy",
    "alertCenterSirenMetadata", "alertCenterSafetyContract",
)


def _cell(value: Any) -> str:
    if value in (None, "", []):
        return "—"
    if isinstance(value, bool):
        return _badge("TRUE" if value else "FALSE")
    if isinstance(value, list):
        return escape(", ".join(str(x) for x in value)) or "—"
    return escape(str(value))


def _badge(value: Any) -> str:
    text = str(value or "UNKNOWN")
    up = text.upper()
    css = "info"
    if up in {"TRUE", "PUBLISHED_ALERT_ROWS", "TRADEABLE", "ACKNOWLEDGED", "CRITICAL_PULSE_ALARM_MP3", "REAL", "SAFE"}:
        css = "good"
    elif up in {"FALSE", "NO_TRADE", "TRADE_WATCH", "SUPPRESSED", "ROUTINE_OR_LOW_VALUE_DIAGNOSTIC", "WAIT", "WARNING", "WARN"}:
        css = "warn"
    elif up in {"CRITICAL", "FATAL", "ERROR", "LIVE_ORDER_REJECTED", "BROKER_DESYNC_FATAL", "KILL_SWITCH_TRIGGERED", "PROTECTION_MISSING", "POSITION_MISMATCH", "DATA_MISSING", "FAIL"}:
        css = "bad"
    return f"<span class='pill {css}'>{escape(text)}</span>"


def _table(rows: list[dict[str, Any]], columns: list[tuple[str, str]], empty_title: str, empty_reason: str) -> str:
    head = "".join(f"<th>{escape(label)}</th>" for _, label in columns)
    if not rows:
        body = (
            f"<tr><td colspan='{len(columns)}'>"
            f"<div class='emptyState'><h3>{escape(empty_title)}</h3>"
            f"<div class='emptyMeta'>{escape(empty_reason)}</div>"
            "<div class='emptyAction'>Safety: dashboard did not fabricate any alert value.</div></div>"
            "</td></tr>"
        )
    else:
        body = "".join("<tr>" + "".join(f"<td>{_cell(row.get(key))}</td>" for key, _ in columns) + "</tr>" for row in rows[:500])
    return f"<div class='tableWrap proTable'><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>"


def _metric_card(title: str, value: Any, subtitle: str = "") -> str:
    return (
        "<div class='card metric alertMetric'>"
        f"<h3>{escape(title)}</h3>"
        f"<div class='v'>{_cell(value)}</div>"
        f"<div class='s'>{escape(str(subtitle or 'Published evidence only'))}</div>"
        "</div>"
    )


def _kv_table(rows: dict[str, Any], empty_title: str = "No metadata available") -> str:
    if not rows:
        return "<div class='emptyState'><h3>" + escape(empty_title) + "</h3><div class='emptyMeta'>No published metadata rows were found.</div><div class='emptyAction'>Safety: no synthetic metadata generated.</div></div>"
    body = "".join(f"<tr><td>{escape(str(k))}</td><td>{_cell(v)}</td></tr>" for k, v in rows.items())
    return f"<div class='tableWrap proTable'><table><thead><tr><th>Field</th><th>Value</th></tr></thead><tbody>{body}</tbody></table></div>"


def render_alert_center_page(context: dict | None = None) -> str:
    data = context or {}
    summary = data.get("summary") or {}
    empty = data.get("empty_state") or {"is_empty": True, "message": "No alert rows found.", "fake_rows": False}
    meta = data.get("siren_metadata") or {}
    safety = data.get("safety_contract") or {}
    data_state = data.get("data_truth_status", "DATA_MISSING")
    alert_cols = [
        ("timestamp", "Time"), ("symbol", "Symbol"), ("severity", "Severity"), ("event_type", "Event"),
        ("message", "Message"), ("siren_eligible", "Siren"), ("telegram_eligible", "Telegram"),
        ("chart_attachment_eligible", "Chart"), ("suppression_reason", "Suppression"), ("next_action", "Next Action"),
    ]
    return f"""
<section id="alertCenterPage" class="registryContent alertCenterPage" data-page-id="alertcenter" data-readonly="true">
  <div class="title alertTitle">
    <div>
      <div class="eyebrow">OptionEdge_AI • Alert Center</div>
      <h1>Alert Center / Siren Intelligence</h1>
      <p>Critical alerts, siren eligibility, Telegram policy, suppression and browser-safe audio metadata from published evidence only.</p>
    </div>
    <div class="pill">Data State: {_badge(data_state)}</div>
  </div>

  <section id="alertCenterSummary" class="proPanel alertSummaryPanel">
    <div class="decisionBanner {'bad' if str(data_state).upper() == 'DATA_MISSING' else 'good'}">
      <b>What</b>: {_badge(data_state)}
      <span class="alertInlineGap"><b>Why</b>: {escape(str(empty.get('message', 'Published alert rows available.')))}</span>
      <span class="alertInlineGap"><b>Next Action</b>: Review critical rows, siren eligibility and suppression policy before enabling external notification workflows.</span>
    </div>
    <div class="grid kpi alertMetricGrid">
      {_metric_card('Critical Alerts', summary.get('critical_count'), 'Immediate attention rows')}
      {_metric_card('Total Alerts', summary.get('total_alerts'), 'Selected-symbol filtered rows')}
      {_metric_card('Siren Eligible', summary.get('siren_eligible_count'), 'Critical Pulse policy')}
      {_metric_card('Telegram Eligible', summary.get('telegram_eligible_count'), 'Meaningful alert policy')}
      {_metric_card('Suppressed', summary.get('suppressed_low_value_count'), 'Routine/low-value rows')}
      {_metric_card('Muted / Snoozed', str(summary.get('muted_count', 0)) + '/' + str(summary.get('snoozed_count', 0)), 'User alert controls')}
      {_metric_card('Sound Profile', summary.get('sound_profile') or meta.get('sound_profile'), 'Browser-safe metadata')}
      {_metric_card('Selected Symbol', data.get('selected_symbol'), 'Global dashboard scope')}
    </div>
  </section>

  <section id="alertCenterCritical" class="proPanel"><h3>Critical Active Alerts</h3>{_table(data.get('critical_alert_rows') or [], alert_cols, 'No critical alert rows found', 'No CRITICAL/FATAL/ERROR published alert rows matched the selected symbol.')}</section>
  <section id="alertCenterSiren" class="proPanel"><h3>Siren Eligible Alerts</h3>{_table(data.get('siren_eligible_rows') or [], alert_cols, 'No siren eligible rows found', 'No published alert row met the execution/risk-critical siren policy.')}</section>
  <section id="alertCenterTelegram" class="proPanel"><h3>Telegram Eligible Alerts</h3>{_table(data.get('telegram_eligible_rows') or [], alert_cols, 'No Telegram eligible rows found', 'Startup/routine/no-trade diagnostics stay suppressed from meaningful Telegram policy.')}</section>
  <section id="alertCenterSuppressed" class="proPanel"><h3>Suppressed Low-Value Alerts</h3>{_table(data.get('suppressed_low_value_rows') or [], alert_cols, 'No suppressed rows found', 'No routine/low-value diagnostic rows are currently published for this scope.')}</section>
  <section id="alertCenterMuted" class="proPanel"><h3>Muted / Snoozed / Acknowledged</h3>{_table((data.get('muted_rows') or []) + (data.get('snoozed_rows') or []) + (data.get('acknowledged_rows') or []), alert_cols, 'No muted, snoozed, or acknowledged rows found', 'No user alert-control rows are available for this scope.')}</section>
  <section id="alertCenterPolicy" class="proPanel"><h3>Notification Policy Rows</h3>{_table(data.get('notification_policy_rows') or [], alert_cols, 'No policy rows found', 'No notification policy classification rows are currently published.')}</section>
  <div class="grid two alertBottomGrid">
    <section id="alertCenterSirenMetadata" class="proPanel"><h3>Browser-Safe Siren Metadata</h3><p class="muted">The page exposes siren metadata only; it does not autoplay external files or send notifications.</p>{_kv_table(meta, 'No siren metadata available')}</section>
    <section id="alertCenterSafetyContract" class="proPanel"><h3>Safety Contract</h3><p class="muted">No broker/Kite/Telegram send/order/historical fetch from this page. No live decision recompute.</p>{_kv_table(safety, 'No safety contract metadata available')}</section>
  </div>
</section>
"""
