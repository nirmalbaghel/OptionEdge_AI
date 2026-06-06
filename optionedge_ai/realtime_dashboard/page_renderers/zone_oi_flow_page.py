from __future__ import annotations


def render_zone_oi_flow_page(context: dict | None = None) -> str:
    return """
<section id="page-zoneoiflow" class="page oe-zone-flow-page">
  <div class="title"><div><h1>Zone + OI Flow Intelligence</h1><p>Supply/demand zones, OI build-up, call/put writing, covering/unwinding and trap-risk confluence from already-published truth rows only. No broker fetch, no fake rows, no decision recompute.</p></div></div>
  <div class="pageActions"><button class="downloadBtn" onclick="downloadDashboardPage('zone_oi_flow_intelligence')">Download Zone/OI Flow Data</button></div>
  <div id="zoneOiFlowSummary" class="grid kpi"></div>
  <div class="grid two" style="margin-top:14px">
    <div class="proPanel"><h3>Supply / Demand Zones</h3><p class="tableHeaderNote">Nearest dynamic zones, freshness, retests, invalidation, RR and decision impact.</p><div id="zoneOiFlowZones" class="tableWrap proTable"></div></div>
    <div class="proPanel"><h3>OI Build-up & Options Flow</h3><p class="tableHeaderNote">Side-specific long/short build-up, call/put writing, unwinding and short covering.</p><div id="zoneOiFlowStates" class="tableWrap proTable"></div></div>
  </div>
  <div class="grid two" style="margin-top:14px">
    <div class="proPanel"><h3>Confluence & Decision Impact</h3><p class="tableHeaderNote">Zone + OI + context agreement, trap risk, entry quality and confidence impact.</p><div id="zoneOiFlowConfluence" class="tableWrap proTable"></div></div>
    <div class="proPanel"><h3>Exit Monitoring Impact</h3><p class="tableHeaderNote">Open-trade impact: reached supply/demand with adverse writing, OI flip and exit escalation reason.</p><div id="zoneOiFlowExit" class="tableWrap proTable"></div></div>
  </div>
  <div class="grid two" style="margin-top:14px">
    <div class="proPanel"><h3>Replay Visibility</h3><p class="tableHeaderNote">Candle-by-candle zone/OI/trap status without lookahead.</p><div id="zoneOiFlowReplay" class="tableWrap proTable"></div></div>
    <div class="proPanel"><h3>Gap Coverage / Data Truth</h3><p class="tableHeaderNote">Implemented/blocked buckets and data sufficiency status.</p><div id="zoneOiFlowCoverage" class="tableWrap proTable"></div></div>
  </div>
</section>
"""
