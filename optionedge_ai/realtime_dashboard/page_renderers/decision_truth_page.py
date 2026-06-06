"""Decision Truth Journey dashboard page renderer.

This renderer is intentionally read-only. It returns static page HTML that is
populated by the existing dashboard JavaScript from already-published
``dashboard_pages.decision_truth_outputs`` payload data. It does not import or
run broker, Kite, or decision-pipeline code.

Phase 4 adds a scoped, UAT-friendly visual shell for this page only. It keeps
all Phase 3 registry contracts intact and preserves the same data element IDs
used by the existing dashboard JavaScript.
"""

from __future__ import annotations

EXPECTED_SECTION_IDS = (
    "decisionTruthActionBanner",
    "decisionTruthCards",
    "decisionTruthJourney",
    "strategyConstructionTruth",
    "expiryDecisionTruth",
    "strikeCandidateTruth",
    "executablePricingTruth",
    "tradableOpportunityTruth",
    "lateEntryTruth",
    "exitTruthTable",
    "backtestTruthTable",
    "lossAttributionTruth",
    "decisionLatencyTruth",
    "decisionTruthContract",
    "decisionTruthGuidancePanel",
    "decisionTruthProxyWarning",
    "decisionTruthEmptyGuidance",
)


def _page_guidance_html() -> str:
    """Return static UAT guidance for the read-only Decision Truth page."""

    return """<aside id=\"decisionTruthGuidancePanel\" class=\"dtjGuidancePanel\" aria-label=\"Decision Truth page guidance\"><div class=\"dtjPanelTitle\"><span>ⓘ</span><b>Page Guidance</b></div><div class=\"dtjGuideBlock\"><b>Purpose</b><p>Explain the full published decision path: what happened, why it happened, and what the next safe user action is.</p></div><div class=\"dtjGuideBlock\"><b>When to use</b><p>Use after a scan, replay, approval, rejection, wait state, exit decision, or loss review.</p></div><div class=\"dtjGuideBlock\"><b>Good state</b><p>Data truth is REAL, pricing is EXECUTABLE_BID_ASK, risk is PASS, and the next action is explicit.</p></div><div class=\"dtjGuideBlock\"><b>Bad / unsafe state</b><p>DATA_UNSAFE, INDEX_PROXY_BACKTEST, EXIT_REQUIRED, weak depth, missing bid/ask, stale quote, or unclear next action.</p></div><div class=\"dtjGuideBlock\"><b>Data source</b><p>Reads StrategyDecisionTruth, executable pricing, expiry/strike optimizer, tradability, exit truth, backtest truth, loss attribution, and latency snapshots.</p></div><ul class=\"dtjGuideList\"><li>No broker or Kite call from this page.</li><li>No decision recomputation from dashboard refresh.</li><li>No fake zeros when data is missing.</li><li>All tables stay selected-symbol aware.</li></ul></aside>"""


def render_decision_truth_page(context: dict | None = None) -> str:
    """Return the Decision Truth Journey page HTML only.

    The ``context`` argument is reserved for later page-wise renderer migration
    and is intentionally unused. The page remains compatible with the existing
    dashboard payload and JavaScript rendering functions.
    """

    return """
<section id=\"page-decisiontruth\" class=\"page decisionTruthPage\" data-dashboard-page=\"decisiontruth\" data-contract-key=\"decision_truth_outputs\" data-selected-symbol-supported=\"true\" data-empty-state-support=\"true\">
  <div class=\"title dtjTitle\">
    <div>
      <div class=\"dtjEyebrow\">OptionEdge_AI · Institutional Decision Transparency</div>
      <h1>Decision Truth Journey</h1>
      <p>Action-first read-only view of Phase 1A–1F truth outputs: approval/rejection/wait reason, executable pricing, expiry/strike construction, late-entry checks, exit truth, backtest mode, loss attribution and latency.</p>
    </div>
  </div>

  <div class=\"decisionTruthNotice dtjReadOnlyNotice\"><b>Read-only dashboard contract:</b> published snapshots only · no broker/Kite fetch · no decision-pipeline run · no live order from dashboard · missing values show as empty-state/warning, never fake zeros.</div>

  <div id=\"decisionTruthActionBanner\" class=\"dtjActionBanner\" aria-label=\"Decision Truth action summary\">
    <div class=\"dtjActionCell primary\"><span class=\"dtjActionLabel\">Final Decision</span><strong>NO DECISION</strong><small>Waiting for published decision truth.</small></div>
    <div class=\"dtjActionCell\"><span class=\"dtjActionLabel\">Why</span><strong>NO DATA</strong><small>Reason appears after a scan/replay publishes truth.</small></div>
    <div class=\"dtjActionCell\"><span class=\"dtjActionLabel\">Next Action</span><strong>RUN PAPER SCAN</strong><small>Generate one decision cycle.</small></div>
    <div class=\"dtjActionCell\"><span class=\"dtjActionLabel\">Data Truth</span><strong>UNKNOWN</strong><small>No fabricated truth.</small></div>
    <div class=\"dtjActionCell\"><span class=\"dtjActionLabel\">Backtest Truth</span><strong>UNKNOWN</strong><small>Proxy warning stays visible.</small></div>
    <div class=\"dtjActionCell\"><span class=\"dtjActionLabel\">Pricing Truth</span><strong>UNKNOWN</strong><small>Bid/ask proof expected.</small></div>
    <div class=\"dtjActionCell\"><span class=\"dtjActionLabel\">Risk Status</span><strong>UNKNOWN</strong><small>Risk gate result pending.</small></div>
  </div>

  <div id=\"decisionTruthProxyWarning\" class=\"dtjProxyWarning\"><b>Proxy warning:</b> Index-proxy estimate only. This is not exact option premium P&amp;L. Treat proxy backtest output as indicative only until REAL_OPTION_PREMIUM_BACKTEST truth is available.</div>

  <div id=\"decisionTruthEmptyGuidance\" class=\"dtjEmptyGuidance\"><b>No decision truth yet.</b><span>Run PAPER/SHADOW scan or Backtest Replay Pro so the pipeline publishes StrategyDecisionTruth, executable pricing, backtest truth, loss attribution, and latency snapshots. This page will not generate or invent values itself.</span></div>

  <div id=\"decisionTruthCards\" class=\"dtjMetricGrid grid kpi\"></div>

  <div class=\"dtjMainGrid\">
    <div class=\"dtjContentStack\">
      <section class=\"dtjPanel dtjJourneyPanel\"><div class=\"dtjSectionHead\"><span>1.</span><h3>Decision Journey</h3><em>What / Why / Next Action</em></div><p class=\"tableHeaderNote\">Market View → Tradable Opportunity → Strategy → Expiry → Strike → Executable RR → Final Decision / Next Action.</p><div id=\"decisionTruthJourney\" class=\"tableWrap proTable\"></div></section>
      <section class=\"dtjPanel\"><div class=\"dtjSectionHead\"><span>2.</span><h3>Strategy Construction Truth</h3><em>Selected structure</em></div><p class=\"tableHeaderNote\">Selected strategy, expiry source, strike source, spread width and rejection stage. Missing fields stay blank instead of fake zeros.</p><div id=\"strategyConstructionTruth\" class=\"tableWrap proTable\"></div></section>
      <section class=\"dtjPanel\"><div class=\"dtjSectionHead\"><span>3.</span><h3>Expiry Decision</h3><em>Accepted / rejected expiries</em></div><p class=\"tableHeaderNote\">Selected expiry, score, rejected expiries and reasons from Phase 1C where available.</p><div id=\"expiryDecisionTruth\" class=\"tableWrap proTable\"></div></section>
      <section class=\"dtjPanel\"><div class=\"dtjSectionHead\"><span>4.</span><h3>Strike Candidate Ranking</h3><em>Wide readable table</em></div><p class=\"tableHeaderNote\">Wide table with horizontal scroll: selected strikes, rejected combinations and executable candidate quality.</p><div id=\"strikeCandidateTruth\" class=\"tableWrap proTable\"></div></section>
      <section class=\"dtjPanel\"><div class=\"dtjSectionHead\"><span>5.</span><h3>Executable Pricing / RR Truth</h3><em>Midpoint vs executable</em></div><p class=\"tableHeaderNote\">Midpoint RR vs executable RR, bid/ask/depth warnings and RR input source from Phase 1B.</p><div id=\"executablePricingTruth\" class=\"tableWrap proTable\"></div></section>
      <section class=\"dtjPanel\"><div class=\"dtjSectionHead\"><span>6.</span><h3>Direction vs Tradable Opportunity</h3><em>Direction is not approval</em></div><p class=\"tableHeaderNote\">Tradability state, score, next action and wait/no-trade reason. A bullish/bearish market view is not automatically a trade.</p><div id=\"tradableOpportunityTruth\" class=\"tableWrap proTable\"></div></section>
      <section class=\"dtjPanel\"><div class=\"dtjSectionHead\"><span>7.</span><h3>Late Entry Detector</h3><em>Chase / pullback / retest</em></div><p class=\"tableHeaderNote\">Trend maturity, late-chase, premium expansion and wait-for-retest evidence.</p><div id=\"lateEntryTruth\" class=\"tableWrap proTable\"></div></section>
      <section class=\"dtjPanel\"><div class=\"dtjSectionHead\"><span>8.</span><h3>Exit Truth / Spread Value Truth</h3><em>Hold safe vs exit required</em></div><p class=\"tableHeaderNote\">True multi-leg liquidation/close-cost truth, spread loss/profit, protection/fill/position safety.</p><div id=\"exitTruthTable\" class=\"tableWrap proTable\"></div></section>
      <section class=\"dtjPanel\"><div class=\"dtjSectionHead\"><span>9.</span><h3>Backtest Truth</h3><em>Real / partial / proxy</em></div><p class=\"tableHeaderNote\">Shows INDEX_PROXY_BACKTEST / PARTIAL_OPTION_DATA_BACKTEST / REAL_OPTION_PREMIUM_BACKTEST and missing-data impact. Proxy warning must stay visible.</p><div id=\"backtestTruthTable\" class=\"tableWrap proTable\"></div></section>
      <section class=\"dtjPanel\"><div class=\"dtjSectionHead\"><span>10.</span><h3>Loss Attribution</h3><em>Root-cause view</em></div><p class=\"tableHeaderNote\">Primary/secondary loss reason, evidence, confidence, recommendation and next fix area.</p><div id=\"lossAttributionTruth\" class=\"tableWrap proTable\"></div></section>
      <section class=\"dtjPanel\"><div class=\"dtjSectionHead\"><span>11.</span><h3>Decision Latency</h3><em>Slowest stage / SLA</em></div><p class=\"tableHeaderNote\">Slowest stage, SLA status and stage timings. Used for diagnosis only; dashboard refresh does not recompute decisions.</p><div id=\"decisionLatencyTruth\" class=\"tableWrap proTable\"></div></section>
      <section class=\"dtjPanel\"><div class=\"dtjSectionHead\"><span>12.</span><h3>Read-Only Dashboard Contract</h3><em>Safety proof</em></div><div id=\"decisionTruthContract\" class=\"tableWrap proTable\"></div></section>
    </div>
    """ + _page_guidance_html() + """
  </div>
</section>"""
