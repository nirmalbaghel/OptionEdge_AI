from __future__ import annotations

import csv
from pathlib import Path
from typing import Dict, Iterable, List


class ComplianceReportExporter:
    """Exports compliance-ready CSV files from governance records."""

    def __init__(self, output_dir: str = "data/reports/compliance") -> None:
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def export_rows(self, rows: Iterable[Dict[str, object]], name: str = "compliance_order_report.csv") -> Path:
        path = self.output_dir / name
        rows = list(rows)
        fields: List[str] = []
        preferred = ["timestamp", "instrument", "mode", "strategy", "algo_id", "order_tag", "decision_id", "snapshot_id", "trade_id", "broker_order_id", "config_version", "model_version", "decision_snapshot_hash", "input_market_data_hash", "risk_approval_id", "reason_for_entry", "reason_for_exit", "human_override", "compliance_status"]
        for p in preferred:
            fields.append(p)
        for r in rows:
            for k in r.keys():
                if k not in fields:
                    fields.append(k)
        with path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
            writer.writeheader()
            for r in rows:
                writer.writerow(r)
        return path
