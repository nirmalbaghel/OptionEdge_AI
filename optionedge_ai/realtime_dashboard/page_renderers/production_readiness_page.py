"""Renderer for Production Readiness / Freeze Report page."""
from __future__ import annotations

from html import escape
from typing import Any

from optionedge_ai.realtime_dashboard.production_readiness import build_production_readiness

PRODUCTION_READINESS_SECTION_IDS = {
    "root": "productionReadinessPage",
    "summary": "productionReadinessSummary",
    "phases": "productionReadinessPhases",
    "pages": "productionReadinessPages",
    "endpoints": "productionReadinessEndpoints",
    "safety": "productionReadinessSafety",
    "tests": "productionReadinessTests",
    "static_scan": "productionReadinessStaticScan",
    "manifest": "productionReadinessManifest",
}


def _e(value: Any) -> str:
    return escape(str(value if value is not None else ""))


def _table(rows: list[dict[str, Any]], columns: list[tuple[str, str]]) -> str:
    if not rows:
        return '<div class="emptyState"><h3>No rows available</h3><div class="emptyMeta">The freeze report does not generate fake rows.</div></div>'
    head = "".join(f"<th>{_e(label)}</th>" for _, label in columns)
    body = []
    for row in rows:
        body.append("<tr>" + "".join(f"<td>{_e(row.get(key, ''))}</td>" for key, _ in columns) + "</tr>")
    return f'<div class="tableWrap proTable"><table><thead><tr>{head}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'


def _status(value: Any) -> str:
    upper = str(value or "").upper()
    if upper in {"PASS", "COMPLETED", "REGISTERED", "AVAILABLE", "PRESERVED", "ADDED", "OK", "FREEZE_READY_READ_ONLY_DASHBOARD_UX"}:
        return "pass"
    if upper in {"WARNING", "FREEZE_WITH_WARNINGS_REVIEW_REQUIRED", "PENDING_GENERATION"}:
        return "warn"
    if upper in {"FAIL", "DO_NOT_FREEZE_FIX_STATIC_SAFETY_FINDINGS"}:
        return "fail"
    return "info"


def render_production_readiness_page(context: dict | None = None) -> str:
    data = context or {}
    payload = data if data.get("product_name") else build_production_readiness().to_dict()
    safety = payload.get("safety_contract", {}) or {}
    launch = payload.get("launch_profile_status", {}) or {}
    developer = payload.get("developer_flow_status", {}) or {}
    security = payload.get("security_governance_status", {}) or {}
    performance = payload.get("dashboard_performance_status", {}) or {}
    missing = payload.get("missing_data_policy_status", {}) or {}
    recommendation = payload.get("freeze_recommendation", "")
    return f'''
<section class="registryContent productionReadinessPage" id="productionreadiness" data-page-id="productionreadiness" data-contract="production_readiness">
  <div class="title">
    <div>
      <h1>Production Readiness / Freeze Report</h1>
      <p>Final read-only audit page for dashboard UX hardening, page inventory, endpoints, safety contract, test readiness and delivery pack manifest.</p>
    </div>
    <div class="pill">Score: {_e(payload.get('readiness_score'))} · <span class="status {_status(recommendation)}">{_e(recommendation)}</span></div>
  </div>

  <div class="grid four" id="productionReadinessSummary">
    <div class="card"><h3>Product</h3><div class="big">{_e(payload.get('product_name'))}</div><p>{_e(payload.get('release_version'))}</p></div>
    <div class="card"><h3>Symbol Scope</h3><div class="big">{_e(payload.get('selected_symbol_scope'))}</div><p>Dashboard scope preserved.</p></div>
    <div class="card"><h3>Launch Profile</h3><div class="big">{_e(launch.get('status'))}</div><p>{_e(launch.get('hash'))}</p></div>
    <div class="card"><h3>Developer Flow</h3><div class="big">{_e(developer.get('status'))}</div><p>{_e(developer.get('note'))}</p></div>
  </div>

  <div class="grid two">
    <div class="card"><h3>Security / Governance</h3>{_table([security], [('status','Status'),('static_scan_fail_count','Static Failures'),('credential_policy','Credential Policy'),('config_governance_preserved','Config Governance')])}</div>
    <div class="card"><h3>Performance / Missing Data</h3>{_table([performance, missing], [('status','Status'),('page_api_registry_pages','Page APIs'),('row_limit_policy','Row Limit Policy'),('policy','Missing Data Policy'),('fake_data_policy','Fake Data Policy')])}</div>
  </div>

  <div class="card" id="productionReadinessPhases"><h3>Phase Completion Matrix</h3>{_table(payload.get('completed_phase_summary', []), [('phase','Phase'),('title','Title'),('status','Status')])}</div>
  <div class="card" id="productionReadinessPages"><h3>Dashboard Page Inventory</h3>{_table(payload.get('page_inventory_rows', []), [('page_id','Page ID'),('title','Title'),('nav_group','Group'),('data_contract_key','Contract'),('required_roles','Roles'),('safety_level','Safety'),('status','Status')])}</div>
  <div class="card" id="productionReadinessEndpoints"><h3>Endpoint / Page API Inventory</h3>{_table(payload.get('endpoint_inventory_rows', []), [('endpoint','Endpoint'),('type','Type'),('page_id','Page'),('contract','Contract'),('status','Status')])}</div>
  <div class="card" id="productionReadinessSafety"><h3>Safety Contract Matrix</h3>{_table(payload.get('safety_contract_rows', []), [('page_id','Page'),('broker_kite_call','Broker/Kite'),('telegram_send_from_dashboard','Telegram Send'),('order_api_call','Order API'),('historical_fetch_from_dashboard','Historical Fetch'),('decision_recompute_from_dashboard','Decision Recompute'),('status','Status')])}</div>
  <div class="card" id="productionReadinessStaticScan"><h3>Static Safety Scan</h3>{_table(payload.get('static_safety_scan_rows', []), [('file','File'),('pattern','Pattern'),('status','Status'),('match_count','Matches'),('detail','Detail')])}</div>
  <div class="card" id="productionReadinessTests"><h3>Regression Test Inventory</h3>{_table(payload.get('regression_test_rows', []), [('test_file','Test File'),('phase','Phase'),('status','Status'),('command','Safe Command')])}</div>
  <div class="card"><h3>Known Limitations</h3>{_table(payload.get('known_limitations', []), [('area','Area'),('limitation','Limitation'),('severity','Severity')])}</div>
  <div class="card" id="productionReadinessManifest"><h3>Delivery Pack Manifest</h3>{_table(payload.get('delivery_pack_manifest', []), [('path','Path'),('status','Status'),('purpose','Purpose')])}</div>
  <div class="card"><h3>Read-only Safety Contract</h3>{_table([{'key': k, 'value': v} for k, v in safety.items()], [('key','Contract'),('value','Value')])}</div>
</section>
'''
