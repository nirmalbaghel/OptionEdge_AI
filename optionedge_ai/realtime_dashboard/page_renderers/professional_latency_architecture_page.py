from __future__ import annotations

from html import escape
from typing import Any, Iterable, Mapping


PROFESSIONAL_LATENCY_ARCHITECTURE_SECTION_IDS: tuple[str, ...] = (
    "professionalLatencyArchitecturePage",
    "professionalLatencyHero",
    "professionalLatencyMetrics",
    "professionalLatencyLayers",
    "professionalLatencyMissing",
    "professionalLatencyGapDiagnostics",
    "professionalLatencySourceManifest",
)


def _e(value: Any) -> str:
    return escape(str(value if value is not None else ""))


def _table(rows: Iterable[Mapping[str, Any]], columns: tuple[str, ...], empty: str) -> str:
    row_list = [dict(row) for row in rows if isinstance(row, Mapping)]
    if not row_list:
        return f"<div class='dtjEmptyGuidance'><p>{_e(empty)}</p></div>"
    head = "".join(f"<th>{_e(col)}</th>" for col in columns)
    body = []
    for row in row_list:
        body.append("<tr>" + "".join(f"<td>{_e(row.get(col, ''))}</td>" for col in columns) + "</tr>")
    return f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table>"


def render_professional_latency_architecture_page(context: dict | None = None) -> str:
    data = context or {}
    report = data.get("latency_report") if isinstance(data.get("latency_report"), dict) else data
    readiness = str(report.get("readiness") or data.get("status") or "LATENCY_EVIDENCE_PENDING")
    metrics = list(report.get("metrics") or data.get("metrics") or [])
    layers = list(report.get("layer_assessments") or data.get("layer_assessments") or [])
    missing = list(report.get("missing_metrics") or [])
    gap_diagnostics = list(report.get("evidence_gap_diagnostics") or data.get("evidence_gap_diagnostics") or [])
    manifest = data.get("source_manifest") if isinstance(data.get("source_manifest"), dict) else {}
    source_rows = [
        {
            "category": row.get("category"),
            "status": row.get("status"),
            "rows_read": row.get("rows_read"),
            "rows_returned": row.get("rows_returned"),
            "files_considered": row.get("files_considered"),
        }
        for row in (manifest.get("sources") or [])
        if isinstance(row, Mapping)
    ]
    return f"""
<section id="professionalLatencyArchitecturePage" class="decisionTruthPage professionalLatencyPage" data-page-id="professionallatency" data-contract="professional_latency_architecture" data-readonly="true">
  <div class="title">
    <div>
      <h1>Professional Latency Architecture</h1>
      <p>Layer-wise hot/warm/cold path latency, queue pressure, repair lag, snapshot consistency and bulkhead evidence from published logs only.</p>
    </div>
    <div class="pill">{_e(readiness)}</div>
  </div>

  <div class="pageActions">
    <button class="downloadBtn" onclick="downloadDashboardPage('professional_latency_architecture')">Download JSON</button>
    <button class="downloadBtn" onclick="exportExcel()">Dashboard XLSX</button>
  </div>

  <section id="professionalLatencyHero" class="dtjActionBanner">
    <div class="dtjActionCell"><span class="dtjActionLabel">Samples</span><strong>{_e(report.get("sample_count", 0))}</strong><small>Rows used</small></div>
    <div class="dtjActionCell"><span class="dtjActionLabel">Published Metrics</span><strong>{_e(report.get("published_metric_count", 0))}</strong><small>Mandatory telemetry</small></div>
    <div class="dtjActionCell"><span class="dtjActionLabel">Missing Metrics</span><strong>{_e(report.get("missing_metric_count", 0))}</strong><small>Coverage gaps</small></div>
    <div class="dtjActionCell"><span class="dtjActionLabel">Publisher Blocking</span><strong>{_e(report.get("trade_hot_path_blocks_on_publishers", False))}</strong><small>Must stay false</small></div>
    <div class="dtjActionCell"><span class="dtjActionLabel">Repair Wait</span><strong>{_e(report.get("current_decision_waits_for_repair", False))}</strong><small>Must stay false</small></div>
  </section>

  <div class="grid two" style="margin-top:14px">
    <div class="proPanel">
      <h3>Mandatory Metrics</h3>
      <div id="professionalLatencyMetrics" class="tableWrap proTable">
        {_table(metrics, ("metric", "status", "sample_count", "latest", "p95", "max_value", "target_ms", "risk"), "No latency metrics published for the selected filters.")}
      </div>
    </div>
    <div class="proPanel">
      <h3>Missing Metrics</h3>
      <div id="professionalLatencyMissing" class="tableWrap proTable">
        {_table(({"metric": item} for item in missing), ("metric",), "No mandatory metric gaps detected.")}
      </div>
    </div>
  </div>

  <div class="proPanel" style="margin-top:14px">
    <h3>Evidence Gap Diagnostics</h3>
    <div id="professionalLatencyGapDiagnostics" class="tableWrap proTable">
      {_table(gap_diagnostics, ("metric", "responsible_layer", "expected_source", "producer_fix", "execution_impact"), "No producer evidence gaps detected.")}
    </div>
  </div>

  <div class="proPanel" style="margin-top:14px">
    <h3>Layer Assessment</h3>
    <div id="professionalLatencyLayers" class="tableWrap proTable">
      {_table(layers, ("layer", "current_responsibility", "professional_target", "latency_risk", "api_wait_risk", "blocking_risk", "queue_risk", "status"), "No layer assessment available.")}
    </div>
  </div>

  <div class="proPanel" style="margin-top:14px">
    <h3>Source Manifest</h3>
    <div id="professionalLatencySourceManifest" class="tableWrap proTable">
      {_table(source_rows, ("category", "status", "rows_read", "rows_returned", "files_considered"), "No local source rows matched this page request.")}
    </div>
  </div>
</section>
"""
