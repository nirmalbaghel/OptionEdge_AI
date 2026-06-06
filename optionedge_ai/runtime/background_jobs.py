from __future__ import annotations

import csv
import json
import threading
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from optionedge_ai.unified_truth import UnifiedTruthReadOnlyAuditEngine


@dataclass
class BackgroundJobSnapshot:
    job_name: str
    status: str
    enabled: bool
    last_run_started_at: str = ""
    last_run_finished_at: str = ""
    next_run_at: str = ""
    last_duration_seconds: float = 0.0
    last_result: str = ""
    last_error: str = ""
    report_path: str = ""
    critical_count: int = 0
    warning_count: int = 0
    run_count: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class BackgroundJobRegistry:
    """Small file-backed registry for dashboard/ops visibility.

    This registry is intentionally simple and dependency-free.  It gives the
    dashboard/console a truthful view of non-blocking jobs without forcing those
    jobs through the heavy trading LogRouter on every status update.
    """

    def __init__(self, path: str | Path = "data/state/background_jobs_status.json") -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def upsert(self, snapshot: BackgroundJobSnapshot) -> None:
        with self._lock:
            payload = self._read()
            payload[snapshot.job_name] = snapshot.to_dict()
            tmp = self.path.with_suffix(self.path.suffix + ".tmp")
            tmp.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
            tmp.replace(self.path)

    def _read(self) -> Dict[str, Any]:
        try:
            if self.path.exists():
                data = json.loads(self.path.read_text(encoding="utf-8"))
                return data if isinstance(data, dict) else {}
        except Exception:
            return {}
        return {}


class BackgroundJobManager:
    """Daemon scheduler for heavy health/audit jobs.

    Design rules:
    - never block AppOrchestrator startup;
    - never place orders or call broker execution;
    - write full details to report files, not per-finding LogRouter rows;
    - emit only a compact summary event to the normal audit log.
    """

    def __init__(self, settings: Any, logs: Any, project_root: str | Path) -> None:
        self.settings = settings
        self.logs = logs
        self.project_root = Path(project_root)
        self.registry = BackgroundJobRegistry(self._get("background_jobs.status_path", "data/state/background_jobs_status.json"))
        self._threads: list[threading.Thread] = []
        self._stop = threading.Event()

    def start(self) -> None:
        if not bool(self._get("background_jobs.enabled", True)):
            self._record_disabled("background_jobs", "Background jobs disabled by config")
            return
        self._schedule_unified_truth_audit()

    def stop(self) -> None:
        self._stop.set()

    def _schedule_unified_truth_audit(self) -> None:
        enabled = bool(self._get("unified_truth.audit.enabled", True)) and bool(self._get("unified_truth.audit.run_in_background", True))
        delay = max(0, int(self._get("unified_truth.audit.initial_delay_seconds", 60)))
        interval_minutes = max(0, int(self._get("unified_truth.audit.interval_minutes", 240)))
        job_name = "Unified Truth Read-Only Audit"
        next_run = (datetime.now() + timedelta(seconds=delay)).isoformat(timespec="seconds") if enabled else ""
        snap = BackgroundJobSnapshot(job_name=job_name, status="SCHEDULED" if enabled else "DISABLED", enabled=enabled, next_run_at=next_run)
        self.registry.upsert(snap)
        if not enabled:
            return
        self._log_summary("background_job_scheduled", {
            "job_name": job_name,
            "status": "SCHEDULED",
            "initial_delay_seconds": delay,
            "interval_minutes": interval_minutes,
            "non_blocking": True,
        })
        thread = threading.Thread(
            target=self._run_periodic,
            name="oe-bg-unified-truth-audit",
            daemon=True,
            args=(job_name, delay, interval_minutes, self._run_unified_truth_audit_once),
        )
        thread.start()
        self._threads.append(thread)

    def _run_periodic(self, job_name: str, delay_seconds: int, interval_minutes: int, callback: Callable[[str], None]) -> None:
        if self._stop.wait(delay_seconds):
            return
        while not self._stop.is_set():
            callback(job_name)
            if interval_minutes <= 0:
                return
            next_wait = interval_minutes * 60
            next_run = (datetime.now() + timedelta(seconds=next_wait)).isoformat(timespec="seconds")
            current = self._snapshot(job_name)
            current.next_run_at = next_run
            current.status = "WAITING_NEXT_RUN"
            self.registry.upsert(current)
            if self._stop.wait(next_wait):
                return

    def _run_unified_truth_audit_once(self, job_name: str) -> None:
        started = datetime.now()
        snap = self._snapshot(job_name)
        snap.status = "RUNNING"
        snap.last_run_started_at = started.isoformat(timespec="seconds")
        snap.last_error = ""
        self.registry.upsert(snap)
        max_runtime = max(0, int(self._get("unified_truth.audit.max_runtime_seconds", 120)))
        try:
            # Keep the job bounded by findings count. Python cannot safely kill an
            # in-process thread mid-file-scan, so max_runtime is used as an SLA flag
            # and the scan itself is bounded by max_findings/include_low config.
            engine = UnifiedTruthReadOnlyAuditEngine(self.settings, self.project_root)
            summary, findings = engine.run()
            duration = (datetime.now() - started).total_seconds()
            report_path = self._write_unified_truth_audit_report(summary, findings)
            status = summary.status
            if max_runtime and duration > max_runtime:
                status = "COMPLETED_SLOW_REVIEW_CONFIG"
            finished = datetime.now()
            snap.status = status
            snap.last_run_finished_at = finished.isoformat(timespec="seconds")
            snap.last_duration_seconds = round(duration, 3)
            snap.last_result = f"findings={summary.findings}, high={summary.high_findings}, medium={summary.medium_findings}, low={summary.low_findings}"
            snap.report_path = str(report_path)
            snap.critical_count = int(summary.high_findings)
            snap.warning_count = int(summary.medium_findings + summary.low_findings)
            snap.run_count += 1
            self.registry.upsert(snap)
            self._log_summary("background_unified_truth_audit", {
                "job_name": job_name,
                "status": status,
                "findings": summary.findings,
                "high_findings": summary.high_findings,
                "medium_findings": summary.medium_findings,
                "low_findings": summary.low_findings,
                "scanned_files": summary.scanned_files,
                "duration_seconds": round(duration, 3),
                "report_path": str(report_path),
                "non_blocking": True,
                "per_finding_log_spam_avoided": True,
            })
        except Exception as exc:
            duration = (datetime.now() - started).total_seconds()
            snap.status = "ERROR_NON_BLOCKING"
            snap.last_run_finished_at = datetime.now().isoformat(timespec="seconds")
            snap.last_duration_seconds = round(duration, 3)
            snap.last_error = repr(exc)
            snap.run_count += 1
            self.registry.upsert(snap)
            self._log_summary("background_unified_truth_audit", {
                "job_name": job_name,
                "status": "ERROR_NON_BLOCKING",
                "reason": repr(exc),
                "duration_seconds": round(duration, 3),
                "non_blocking": True,
            })

    def _write_unified_truth_audit_report(self, summary: Any, findings: list[Any]) -> Path:
        report_dir = Path(self._get("unified_truth.audit.report_dir", "data/reports/unified_truth_audit"))
        report_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        json_path = report_dir / f"unified_truth_audit_{stamp}.json"
        csv_path = report_dir / f"unified_truth_audit_findings_{stamp}.csv"
        payload = {
            "summary": summary.to_dict() if hasattr(summary, "to_dict") else dict(summary),
            "findings": [f.to_dict() if hasattr(f, "to_dict") else dict(f) for f in findings],
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "non_blocking_background_job": True,
        }
        json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        if findings:
            rows = payload["findings"]
            fieldnames = sorted({k for row in rows for k in row.keys()})
            with csv_path.open("w", newline="", encoding="utf-8") as fh:
                writer = csv.DictWriter(fh, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerows(rows)
        return json_path

    def _snapshot(self, job_name: str) -> BackgroundJobSnapshot:
        try:
            data = self.registry._read().get(job_name) or {}
            return BackgroundJobSnapshot(**{**BackgroundJobSnapshot(job_name=job_name, status="UNKNOWN", enabled=True).to_dict(), **data})
        except Exception:
            return BackgroundJobSnapshot(job_name=job_name, status="UNKNOWN", enabled=True)

    def _record_disabled(self, job_name: str, reason: str) -> None:
        self.registry.upsert(BackgroundJobSnapshot(job_name=job_name, status="DISABLED", enabled=False, last_result=reason))

    def _log_summary(self, category: str, payload: Dict[str, Any]) -> None:
        try:
            payload.setdefault("timestamp", datetime.now().isoformat(timespec="seconds"))
            self.logs.log(category, payload)
        except Exception:
            # Background jobs must never affect trading/dashboard flow.
            pass

    def _get(self, key: str, default: Any = None) -> Any:
        try:
            return self.settings.get(key, default)
        except Exception:
            return default
