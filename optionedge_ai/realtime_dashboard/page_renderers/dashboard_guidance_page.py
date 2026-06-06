"""Renderer for the Dashboard User Guide / UAT Checklist page."""
from __future__ import annotations

from html import escape
from typing import Any

from optionedge_ai.realtime_dashboard.dashboard_guidance import build_dashboard_guidance

DASHBOARD_GUIDANCE_SECTION_IDS = {
    "root": "dashboardGuidePage",
    "quick_start": "dashboardGuideQuickStart",
    "daily_workflow": "dashboardGuideDailyWorkflow",
    "page_guidance": "dashboardGuidePageGuidance",
    "status_legend": "dashboardGuideStatusLegend",
    "uat_checklist": "dashboardGuideUatChecklist",
    "troubleshooting": "dashboardGuideTroubleshooting",
    "glossary": "dashboardGuideGlossary",
    "safety_contract": "dashboardGuideSafetyContract",
}


def _e(value: Any) -> str:
    return escape(str(value if value is not None else ""))


def _table(rows: list[dict[str, Any]], columns: list[tuple[str, str]]) -> str:
    if not rows:
        return '<div class="emptyState"><h3>No guidance rows available</h3><div class="emptyMeta">The guide does not generate fake rows.</div></div>'
    head = "".join(f"<th>{_e(label)}</th>" for key, label in columns)
    body = []
    for row in rows:
        body.append("<tr>" + "".join(f"<td>{_e(row.get(key, ''))}</td>" for key, label in columns) + "</tr>")
    return f'<div class="tableWrap proTable"><table><thead><tr>{head}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'


def _cards(rows: list[dict[str, Any]]) -> str:
    html = []
    for row in rows:
        html.append(
            '<div class="oe-guide-card">'
            f'<div class="oe-guide-step">{_e(row.get("step"))}</div>'
            f'<h3>{_e(row.get("title"))}</h3>'
            f'<p>{_e(row.get("description"))}</p>'
            f'<div class="oe-guide-meta"><b>Expected:</b> {_e(row.get("expected_status"))}</div>'
            f'<div class="oe-guide-meta"><b>Next Action:</b> {_e(row.get("next_action"))}</div>'
            f'<div class="oe-guide-link">Drilldown: #{_e(row.get("drilldown_page_id"))}</div>'
            '</div>'
        )
    return '<div class="oe-guide-card-grid">' + ''.join(html) + '</div>'


def render_dashboard_guidance_page(context: dict | None = None) -> str:
    data = context or {}
    payload = data if data.get("quick_start_steps") else build_dashboard_guidance(
        selected_symbol=str(data.get("selected_symbol") or "ALL"),
        mode=str(data.get("mode") or "ALL"),
        user_role=str(data.get("user_role") or data.get("current_role") or "VIEWER"),
    ).to_dict()

    quick_start = payload.get("quick_start_steps", []) or []
    workflow = payload.get("daily_workflow_steps", []) or []
    page_guidance = payload.get("page_guidance_rows", []) or []
    status_legend = payload.get("status_legend_rows", []) or []
    safe_actions = payload.get("safe_action_rows", []) or []
    unsafe_actions = payload.get("unsafe_action_rows", []) or []
    uat = payload.get("uat_checklist_rows", []) or []
    troubleshooting = payload.get("troubleshooting_rows", []) or []
    glossary = payload.get("glossary_rows", []) or []
    safety = payload.get("safety_contract", {}) or {}

    return f'''
<section class="registryContent dashboardGuidePage" id="dashboardguide" data-page-id="dashboardguide" data-contract="dashboard_guidance">
  <div class="title">
    <div>
      <h1>Dashboard User Guide / UAT Checklist</h1>
      <p>Read-only professional guide for daily workflow, status interpretation, UAT validation, troubleshooting and safe dashboard usage.</p>
    </div>
    <div class="pill">Symbol: {_e(payload.get('selected_symbol', 'ALL'))} · Mode: {_e(payload.get('mode', 'ALL'))} · Role: {_e(payload.get('user_role', 'VIEWER'))}</div>
  </div>

  <div class="oe-guide-hero">
    <div>
      <div class="oe-guide-kicker">What to open first</div>
      <h2>Start with the Unified Daily Trading Cockpit, then drill down only where the status requires evidence.</h2>
      <p>Green means a page has enough published evidence for that specific status. Amber means wait/verify. Red means unsafe/block/exit investigation. DATA_MISSING means unknown, never zero risk.</p>
    </div>
    <div class="oe-guide-safety">
      <b>Safety Contract</b>
      <span>No broker/Kite/Telegram/order calls.</span>
      <span>No historical fetch.</span>
      <span>No decision recompute.</span>
      <span>No fake market values.</span>
    </div>
  </div>

  <div class="card" id="dashboardGuideQuickStart"><h3>Quick Start Steps</h3>{_cards(quick_start)}</div>
  <div class="card" id="dashboardGuideDailyWorkflow"><h3>Daily Trading Workflow</h3>{_cards(workflow)}</div>

  <div class="card" id="dashboardGuidePageGuidance"><h3>Page-by-Page Guidance</h3>
    {_table(page_guidance, [('page_id','Page ID'),('title','Page'),('nav_group','Group'),('purpose','Purpose'),('when_to_open','When To Open'),('safe_use','Safe Use'),('unsafe_use','Unsafe Use'),('status_to_watch','Status To Watch')])}
  </div>

  <div class="grid two">
    <div class="card" id="dashboardGuideStatusLegend"><h3>Status Legend</h3>{_table(status_legend, [('status','Status'),('meaning','Meaning'),('user_action','User Action')])}</div>
    <div class="card"><h3>Safe Actions</h3>{_table(safe_actions, [('action','Safe Action'),('reason','Reason')])}</div>
  </div>

  <div class="card"><h3>Unsafe Actions</h3>{_table(unsafe_actions, [('action','Unsafe Action'),('risk','Risk')])}</div>

  <div class="card" id="dashboardGuideUatChecklist"><h3>UAT Checklist</h3>
    {_table(uat, [('section','Section'),('check','Check'),('expected_evidence','Expected Evidence'),('pass_condition','Pass Condition'),('fail_action','Fail Action'),('page_id','Page')])}
  </div>

  <div class="grid two">
    <div class="card" id="dashboardGuideTroubleshooting"><h3>Troubleshooting</h3>{_table(troubleshooting, [('problem','Problem'),('likely_cause','Likely Cause'),('safe_resolution','Safe Resolution')])}</div>
    <div class="card" id="dashboardGuideGlossary"><h3>Glossary</h3>{_table(glossary, [('term','Term'),('meaning','Meaning')])}</div>
  </div>

  <div class="card" id="dashboardGuideSafetyContract"><h3>Read-only Safety Contract</h3>
    {_table([{'key': k, 'value': v} for k, v in safety.items()], [('key','Contract'),('value','Value')])}
  </div>
</section>
'''
