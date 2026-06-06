from __future__ import annotations

from html import escape
from typing import Any

PAPER_MARKET_DAY_VALIDATION_SECTION_IDS: tuple[str, ...] = (
    "paperMarketValidationPage",
    "paperValidationStart",
    "paperValidationEnd",
    "paperValidationHero",
    "paperValidationKpis",
    "paperValidationReadiness",
    "paperValidationMarketDays",
    "paperValidationNoTrade",
    "paperValidationGates",
    "paperValidationPerformance",
    "paperValidationStrategy",
    "paperValidationMissed",
    "paperValidationLatency",
    "paperValidationExit",
    "paperValidationDataTruth",
)


def _e(value: Any) -> str:
    return escape(str(value if value is not None else ""))


def render_paper_market_day_validation_page(context: dict | None = None) -> str:
    data = context or {}
    status = data.get("status") or "WAITING_FOR_MARKET_DAY_DATA"
    return f"""
<section id="paperMarketValidationPage" class="paperMarketValidationPage" data-page-id="papermarketvalidation" data-contract="paper_market_day_validation" data-readonly="true">
  <div class="title">
    <div>
      <h1>Paper Market-Day Validation</h1>
      <p>5-10 market-day PAPER proof pack for scans, trade approvals, no-trade gates, latency breaches, P&L, exits, missed opportunities and LIVE-readiness evidence.</p>
    </div>
    <div class="pill">{_e(status)}</div>
  </div>

  <div class="pageActions paperValidationActions" id="paperValidationToolbar">
    <input id="paperValidationStart" type="date" aria-label="Paper validation start date"/>
    <input id="paperValidationEnd" type="date" aria-label="Paper validation end date"/>
    <button class="downloadBtn primaryLite" onclick="applyPaperValidationDateRange()">Apply Dates</button>
    <button class="downloadBtn" onclick="setPaperValidationRange(1)">Today</button>
    <button class="downloadBtn" onclick="setPaperValidationRange(5)">Last 5 Days</button>
    <button class="downloadBtn" onclick="setPaperValidationRange(10)">Last 10 Days</button>
    <button class="downloadBtn" onclick="downloadDashboardPage('paper_market_day_validation')">Download JSON</button>
    <button class="downloadBtn" onclick="downloadPaperValidationCsv()">Download CSV</button>
    <button class="downloadBtn" onclick="exportExcel()">Dashboard XLSX</button>
  </div>

  <div id="paperValidationHero" class="symbolHero"></div>
  <div id="paperValidationKpis" class="grid kpi"></div>

  <div class="grid two" style="margin-top:14px">
    <div class="proPanel">
      <h3>LIVE Readiness Components</h3>
      <p class="tableHeaderNote">Score uses only published PAPER/runtime evidence. External Zerodha/SEBI compliance remains a separate dependency.</p>
      <div id="paperValidationReadiness" class="tableWrap proTable"></div>
    </div>
    <div class="proPanel">
      <h3>Market-Day Summary</h3>
      <p class="tableHeaderNote">Date-wise scans, approvals, PAPER trades, NO_TRADE count, timeout breaches, data issues and top blocker.</p>
      <div id="paperValidationMarketDays" class="tableWrap proTable"></div>
    </div>
  </div>

  <div class="grid two" style="margin-top:14px">
    <div class="proPanel">
      <h3>NO_TRADE Reason Breakdown</h3>
      <div id="paperValidationNoTrade" class="tableWrap proTable"></div>
    </div>
    <div class="proPanel">
      <h3>Responsible Gate Breakdown</h3>
      <div id="paperValidationGates" class="tableWrap proTable"></div>
    </div>
  </div>

  <div class="grid two" style="margin-top:14px">
    <div class="proPanel">
      <h3>Trade Performance</h3>
      <div id="paperValidationPerformance" class="tableWrap proTable"></div>
    </div>
    <div class="proPanel">
      <h3>Per-Strategy Performance</h3>
      <div id="paperValidationStrategy" class="tableWrap proTable"></div>
    </div>
  </div>

  <div class="grid two" style="margin-top:14px">
    <div class="proPanel">
      <h3>Missed Opportunity Review</h3>
      <div id="paperValidationMissed" class="tableWrap proTable"></div>
    </div>
    <div class="proPanel">
      <h3>Latency / Time Breach Audit</h3>
      <div id="paperValidationLatency" class="tableWrap proTable"></div>
    </div>
  </div>

  <div class="grid two" style="margin-top:14px">
    <div class="proPanel">
      <h3>Exit Accuracy</h3>
      <div id="paperValidationExit" class="tableWrap proTable"></div>
    </div>
    <div class="proPanel">
      <h3>Data Truth / Quote Quality</h3>
      <div id="paperValidationDataTruth" class="tableWrap proTable"></div>
    </div>
  </div>
</section>
"""
