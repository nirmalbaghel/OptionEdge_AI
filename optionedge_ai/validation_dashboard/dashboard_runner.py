from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

from optionedge_ai.config.settings import Settings
from .data_loader import ValidationDataLoader
from .html_report import DashboardHtmlRenderer
from .metrics import ValidationMetricsCalculator


@dataclass
class DashboardRunResult:
    """Output paths and top-level status for a validation dashboard run."""
    status: str
    html_path: str
    json_path: str
    total_trade_records: int
    closed_trades: int
    net_pnl: float
    profit_factor: float
    warnings: list[str]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "status": self.status,
            "html_path": self.html_path,
            "json_path": self.json_path,
            "total_trade_records": self.total_trade_records,
            "closed_trades": self.closed_trades,
            "net_pnl": self.net_pnl,
            "profit_factor": self.profit_factor,
            "warnings": self.warnings,
        }


class ValidationDashboardRunner:
    """Builds paper/shadow validation dashboard from SQLite/CSV audit logs."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.loader = ValidationDataLoader(settings.get("storage.db.url", "sqlite:///data/optionedge_ai.db"), settings.get("storage.csv.base_path", "data/logs"))
        self.metrics = ValidationMetricsCalculator()
        self.renderer = DashboardHtmlRenderer()

    def run(self, start: str | None = None, end: str | None = None, mode: str | None = None, instrument: str | None = None, output_dir: str | None = None) -> DashboardRunResult:
        out = Path(output_dir or self.settings.get("validation_dashboard.output_dir", "data/reports/validation_dashboard"))
        out.mkdir(parents=True, exist_ok=True)
        dataset = self.loader.load(start=start, end=end, mode=mode, instrument=instrument)
        calculated = self.metrics.calculate(dataset, start=start, end=end)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        html_path = out / f"validation_dashboard_{stamp}.html"
        json_path = out / f"validation_dashboard_{stamp}.json"
        self.renderer.render_to_file(calculated, html_path)
        json_path.write_text(json.dumps(calculated.to_dict(), indent=2, ensure_ascii=False, default=str), encoding="utf-8")
        summary = calculated.summary
        return DashboardRunResult("GENERATED", str(html_path), str(json_path), int(summary.get("total_trade_records", 0)), int(summary.get("closed_trades", 0)), float(summary.get("net_pnl", 0.0)), float(summary.get("profit_factor", 0.0)), calculated.validation_warnings)
