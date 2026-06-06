from __future__ import annotations


def _page_header(title: str, subtitle: str) -> str:
    return f"""
  <div class="title"><div><h1>{title}</h1><p>{subtitle}</p></div></div>
  <div class="pageActions"><button class="downloadBtn" onclick="downloadDashboardPage('zone_oi_flow_intelligence')">⇩ Export Zone/OI Published Truth</button></div>
"""


def _selected_symbol_proof(panel_id: str) -> str:
    return f"""
  <div class="proPanel oe-zone-proof-panel"><h3>Selected-Symbol Proof / Data Quality</h3>
    <div id="{panel_id}" class="zoneOiProofGrid"></div>
  </div>
"""


def render_zone_oi_overview_page(context: dict | None = None) -> str:
    return """
<section id="page-zoneoioverview" class="page oe-zone-flow-page oe-zone-vis-page">
""" + _page_header(
        "Zone/OI/Flow Intelligence Overview",
        "Professional selected-symbol view of supply/demand zones, OI build-up, options flow, confluence, volume/order-flow, trap/fakeout, risk governance and exit impact. Read-only published truth only.",
    ) + """
  <div id="zoneOiOverviewAction" class="zoneOiActionBanner"></div>
  <div id="zoneOiOverviewCritical" class="grid kpi zoneOiCriticalGrid"></div>
  <div class="grid two zoneOiEvidenceGrid">
    <div class="proPanel"><h3>Supply / Demand Zone Intelligence</h3><p class="tableHeaderNote">Nearest zones, price location, freshness, retests, flips, target, invalidation and zone RR.</p><div id="zoneOiOverviewZones" class="tableWrap proTable"></div></div>
    <div class="proPanel"><h3>OI Build-up & Options Flow State</h3><p class="tableHeaderNote">Build-up state, options-flow state, call/put writing, unwinding and covering classification.</p><div id="zoneOiOverviewFlow" class="tableWrap proTable"></div></div>
  </div>
  <div class="grid two zoneOiEvidenceGrid">
    <div class="proPanel"><h3>Writing / Unwinding / Covering Classification</h3><p class="tableHeaderNote">First-class interpretation of CE/PE writing, unwinding, short covering and covering-only move risk.</p><div id="zoneOiOverviewWriting" class="tableWrap proTable"></div></div>
    <div class="proPanel"><h3>Zone + OI + VWAP/CPR/Pivot/ORB Confluence</h3><p class="tableHeaderNote">Readable split of confluence fields that were previously buried in a huge table.</p><div id="zoneOiOverviewConfluence" class="tableWrap proTable"></div></div>
  </div>
  <div class="grid two zoneOiEvidenceGrid">
    <div class="proPanel"><h3>Volume / Order-flow Confirmation</h3><p class="tableHeaderNote">Volume expansion/dry-up, absorption, aggressive flow proxy and divergence.</p><div id="zoneOiOverviewOrderFlow" class="tableWrap proTable"></div></div>
    <div class="proPanel"><h3>Trap / Fakeout / Covering-only Risk</h3><p class="tableHeaderNote">Fakeout, failed ORB/VWAP/CPR, stop-hunt and covering-only chase diagnostics.</p><div id="zoneOiOverviewTrap" class="tableWrap proTable"></div></div>
  </div>
  <div class="grid two zoneOiEvidenceGrid">
    <div class="proPanel"><h3>Risk Governance</h3><p class="tableHeaderNote">Small-capital, max-loss, margin, short-premium, theta/premium and data-safety governance.</p><div id="zoneOiOverviewRiskGov" class="tableWrap proTable"></div></div>
    <div class="proPanel"><h3>Exit Impact</h3><p class="tableHeaderNote">Open-trade impact from opposing zones, OI flips, writing pressure, premium collapse and protection truth.</p><div id="zoneOiOverviewExit" class="tableWrap proTable"></div></div>
  </div>
""" + _selected_symbol_proof("zoneOiOverviewProof") + """
</section>
"""


def render_zone_oi_decision_explanation_page(context: dict | None = None) -> str:
    return """
<section id="page-zoneoidecision" class="page oe-zone-flow-page oe-zone-vis-page">
""" + _page_header(
        "Zone/OI Decision Explanation",
        "What / Why / Next Action explanation for how supply/demand, OI flow, confluence, trap risk and governance affected final decision.",
    ) + """
  <div id="zoneOiDecisionAction" class="zoneOiActionBanner"></div>
  <div class="proPanel"><h3>Decision Journey Gate Timeline</h3><p class="tableHeaderNote">Signal → Market Structure → Zone → OI Flow → VWAP/CPR/Pivot/ORB → Volume → Trap → Risk → Exit → Final.</p><div id="zoneOiDecisionTimeline" class="zoneOiGateTimeline"></div></div>
  <div class="grid two zoneOiEvidenceGrid">
    <div class="proPanel"><h3>Decision Influence Evidence</h3><div id="zoneOiDecisionInfluence" class="tableWrap proTable"></div></div>
    <div class="proPanel"><h3>Why Approved / Why Rejected / Why Waiting</h3><div id="zoneOiDecisionWhy" class="tableWrap proTable"></div></div>
  </div>
""" + _selected_symbol_proof("zoneOiDecisionProof") + """
</section>
"""


def render_call_put_writing_monitor_page(context: dict | None = None) -> str:
    return """
<section id="page-callputwriting" class="page oe-zone-flow-page oe-zone-vis-page">
""" + _page_header(
        "Call/Put Writing & Covering Monitor",
        "Dedicated OI-flow monitor for CE/PE writing, unwinding, short covering, long/short build-up, OI wall shift and expiry adjustment risk.",
    ) + """
  <div id="callPutWritingSummary" class="grid kpi zoneOiCriticalGrid"></div>
  <div class="grid two zoneOiEvidenceGrid">
    <div class="proPanel"><h3>CE Writing / Unwinding / Covering</h3><div id="callPutWritingCE" class="tableWrap proTable"></div></div>
    <div class="proPanel"><h3>PE Writing / Unwinding / Covering</h3><div id="callPutWritingPE" class="tableWrap proTable"></div></div>
  </div>
  <div class="grid two zoneOiEvidenceGrid">
    <div class="proPanel"><h3>Build-up State Summary</h3><div id="callPutWritingBuildUp" class="tableWrap proTable"></div></div>
    <div class="proPanel"><h3>OI Wall / Covering-only / Expiry Adjustment</h3><div id="callPutWritingWarnings" class="tableWrap proTable"></div></div>
  </div>
""" + _selected_symbol_proof("callPutWritingProof") + """
</section>
"""


def render_trap_orderflow_risk_monitor_page(context: dict | None = None) -> str:
    return """
<section id="page-traporderflow" class="page oe-zone-flow-page oe-zone-vis-page">
""" + _page_header(
        "Trap/Fakeout & Order-flow Risk Monitor",
        "Fake breakout/breakdown, failed ORB/VWAP/CPR, stop-hunt, low-volume breakout, absorption and order-flow confirmation visibility.",
    ) + """
  <div id="trapOrderflowAction" class="zoneOiActionBanner"></div>
  <div class="grid two zoneOiEvidenceGrid">
    <div class="proPanel"><h3>Trap / Fakeout Risk</h3><div id="trapOrderflowTrap" class="tableWrap proTable"></div></div>
    <div class="proPanel"><h3>Volume / Order-flow Confirmation</h3><div id="trapOrderflowFlow" class="tableWrap proTable"></div></div>
  </div>
  <div class="proPanel"><h3>Decision Impact / Next Action</h3><div id="trapOrderflowDecision" class="tableWrap proTable"></div></div>
""" + _selected_symbol_proof("trapOrderflowProof") + """
</section>
"""


def render_zone_oi_exit_impact_page(context: dict | None = None) -> str:
    return """
<section id="page-zoneoiexitimpact" class="page oe-zone-flow-page oe-zone-vis-page">
""" + _page_header(
        "Zone/OI Exit Impact Monitor",
        "Open-trade management view showing how zones, writing pressure, OI flips, premium collapse and protection truth affect exit readiness.",
    ) + """
  <div id="zoneOiExitAction" class="zoneOiActionBanner"></div>
  <div class="grid two zoneOiEvidenceGrid">
    <div class="proPanel"><h3>Exit Impact Summary</h3><div id="zoneOiExitSummary" class="tableWrap proTable"></div></div>
    <div class="proPanel"><h3>Protection / Fill / Spread Value Truth</h3><div id="zoneOiExitProtection" class="tableWrap proTable"></div></div>
  </div>
  <div class="proPanel"><h3>Exit Reason Evidence</h3><div id="zoneOiExitEvidence" class="tableWrap proTable"></div></div>
""" + _selected_symbol_proof("zoneOiExitProof") + """
</section>
"""


def render_zone_oi_risk_governance_page(context: dict | None = None) -> str:
    return """
<section id="page-zoneoiriskgov" class="page oe-zone-flow-page oe-zone-vis-page">
""" + _page_header(
        "Zone/OI Risk Governance",
        "Governance visibility for small-capital guard, max-loss truth, margin truth, short-premium restriction, theta/premium risk, liquidity and Zone/OI data safety.",
    ) + """
  <div id="zoneOiRiskGovAction" class="zoneOiActionBanner"></div>
  <div class="grid two zoneOiEvidenceGrid">
    <div class="proPanel"><h3>Governance Status</h3><div id="zoneOiRiskGovStatus" class="tableWrap proTable"></div></div>
    <div class="proPanel"><h3>Missing Governance Fields</h3><div id="zoneOiRiskGovMissing" class="tableWrap proTable"></div></div>
  </div>
""" + _selected_symbol_proof("zoneOiRiskGovProof") + """
</section>
"""


def render_zone_oi_backtest_replay_page(context: dict | None = None) -> str:
    return """
<section id="page-zoneoireplay" class="page oe-zone-flow-page oe-zone-vis-page">
""" + _page_header(
        "Zone/OI Backtest & Replay Visibility",
        "Candle-wise visibility of zone state, OI build-up, writing/unwinding/covering, trap/fakeout, decision impact and exit reaction.",
    ) + """
  <div id="zoneOiReplayAction" class="zoneOiActionBanner"></div>
  <div class="grid two zoneOiEvidenceGrid">
    <div class="proPanel"><h3>Date Backtest Entry / Exit Zone-OI Context</h3><div id="zoneOiReplayEntryExit" class="tableWrap proTable"></div></div>
    <div class="proPanel"><h3>Candle-wise Replay Timeline</h3><div id="zoneOiReplayTimeline" class="tableWrap proTable"></div></div>
  </div>
  <div class="proPanel"><h3>Reports / Export Fields Coverage</h3><div id="zoneOiReplayExportFields" class="tableWrap proTable"></div></div>
""" + _selected_symbol_proof("zoneOiReplayProof") + """
</section>
"""


def render_zone_oi_data_truth_page(context: dict | None = None) -> str:
    return """
<section id="page-zoneoidatatruth" class="page oe-zone-flow-page oe-zone-vis-page">
""" + _page_header(
        "Zone/OI Data Truth Coverage",
        "Data-quality coverage for Zone/OI dashboard inputs: OI snapshots, multi-snapshot comparison, zone candle sources, stale/missing/partial flags and no-fabrication proof.",
    ) + """
  <div id="zoneOiDataTruthAction" class="zoneOiActionBanner"></div>
  <div class="grid two zoneOiEvidenceGrid">
    <div class="proPanel"><h3>Zone/OI Data Truth</h3><div id="zoneOiDataTruthStatus" class="tableWrap proTable"></div></div>
    <div class="proPanel"><h3>Coverage / Readiness / Contract</h3><div id="zoneOiDataTruthCoverage" class="tableWrap proTable"></div></div>
  </div>
""" + _selected_symbol_proof("zoneOiDataTruthProof") + """
</section>
"""
