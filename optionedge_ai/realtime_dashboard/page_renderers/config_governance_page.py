"""Config Governance & Approval dashboard page renderer.

Static renderer only. It does not call broker/Kite/Telegram, does not place
orders, and does not recompute decisions.
"""
from __future__ import annotations

REQUIRED_SECTION_IDS = (
    "configGovernancePage",
    "configGovernanceSummary",
    "configGovernancePendingRequests",
    "configGovernanceHistory",
    "configGovernanceMaskedDiff",
    "configGovernanceAudit",
    "configGovernanceSafetyContract",
)


def render_config_governance_page(context: dict | None = None) -> str:
    data = context or {}
    role = str(data.get("current_role", "ADMIN"))
    return f"""
<section id=\"page-configgovernance\" class=\"page configGovernancePage\" data-page=\"configgovernance\">
  <div id=\"configGovernancePage\" class=\"dtjPageHeader\">
    <div>
      <div class=\"dtjBrand\">OptionEdge_AI • Secure Config Governance</div>
      <h2>Config Governance & Approval</h2>
      <p>Auth-gated, masked, auditable YAML configuration changes. No broker/Kite/Telegram/order API calls from this page.</p>
    </div>
    <span class=\"dtjModeBadge warn\">Admin Approval Workflow</span>
  </div>

  <div id=\"configGovernanceSummary\" class=\"dtjActionBanner\">
    <div class=\"dtjActionCell\"><label>Governance</label><strong data-bind=\"governance_status\">OPTIONAL</strong><span>Old developer flow is preserved when governance is disabled.</span></div>
    <div class=\"dtjActionCell\"><label>Current Role</label><strong>{role}</strong><span>Role-aware approval and request-only controls.</span></div>
    <div class=\"dtjActionCell\"><label>Protected Paths</label><strong>LIVE / RISK / BROKER</strong><span>Protected updates require admin approval by default.</span></div>
    <div class=\"dtjActionCell\"><label>Secret Handling</label><strong>MASKED</strong><span>Full tokens, secrets and chat IDs are never rendered.</span></div>
  </div>

  <div class=\"dtjMainGrid\">
    <div class=\"dtjPanel wide\" id=\"configGovernancePendingRequests\">
      <h3>Pending Requests</h3>
      <div class=\"tableWrap\"><table class=\"proTable\"><thead><tr><th>Request ID</th><th>Actor</th><th>Role</th><th>Risk</th><th>Status</th><th>Target Keys</th><th>Requested At</th></tr></thead><tbody id=\"configGovernancePendingBody\"><tr><td colspan=\"7\">No pending requests. Submit a config change request to generate governance rows.</td></tr></tbody></table></div>
    </div>
    <div class=\"dtjPanel\" id=\"configGovernanceSafetyContract\">
      <h3>Safety Contract</h3>
      <ul>
        <li>No broker/Kite API call from this page.</li>
        <li>No Telegram API call from this page.</li>
        <li>No order placement from this page.</li>
        <li>No decision recomputation from this page.</li>
        <li>Masked diff only; no full secrets.</li>
      </ul>
    </div>
    <div class=\"dtjPanel wide\" id=\"configGovernanceMaskedDiff\">
      <h3>Masked Diff / Approval Detail</h3>
      <div class=\"tableWrap\"><table class=\"proTable\"><thead><tr><th>Key</th><th>Old Value</th><th>New Value</th><th>Approval</th><th>Validation</th></tr></thead><tbody id=\"configGovernanceDiffBody\"><tr><td colspan=\"5\">Select a request to review masked old/new values.</td></tr></tbody></table></div>
    </div>
    <div class=\"dtjPanel wide\" id=\"configGovernanceHistory\">
      <h3>Request History</h3>
      <div class=\"tableWrap\"><table class=\"proTable\"><thead><tr><th>Request ID</th><th>Change Type</th><th>Risk</th><th>Status</th><th>Approved By</th><th>Backup</th><th>Rollback Ref</th></tr></thead><tbody id=\"configGovernanceHistoryBody\"><tr><td colspan=\"7\">No request history available.</td></tr></tbody></table></div>
    </div>
    <div class=\"dtjPanel wide\" id=\"configGovernanceAudit\">
      <h3>Governance Audit Trail</h3>
      <div class=\"tableWrap\"><table class=\"proTable\"><thead><tr><th>Event Time</th><th>Event</th><th>Request</th><th>Actor</th><th>Status</th><th>Masked Payload</th></tr></thead><tbody id=\"configGovernanceAuditBody\"><tr><td colspan=\"6\">No audit rows found. Audit rows will appear after request/approve/apply actions.</td></tr></tbody></table></div>
    </div>
  </div>
</section>
"""
