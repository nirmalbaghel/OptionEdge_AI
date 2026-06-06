from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping


@dataclass(frozen=True)
class DashboardVisibilitySource:
    category: str
    row_count: int
    file_count: int
    sample_files: List[str]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class DashboardVisibilityHealth:
    status: str
    message: str
    db_path: str
    db_exists: bool
    csv_base_path: str
    csv_base_exists: bool
    total_rows_loaded: int
    non_empty_categories: int
    selected_instrument: str
    selected_mode: str
    selected_start: str
    selected_end: str
    likely_blank_reason: str
    recommended_action: str
    sources: List[DashboardVisibilitySource]

    def to_dict(self) -> Dict[str, Any]:
        out = asdict(self)
        out["sources"] = [s.to_dict() if hasattr(s, "to_dict") else dict(s) for s in self.sources]
        return out


def build_visibility_health(
    *,
    data: Mapping[str, Iterable[Mapping[str, Any]]],
    db_path: Path,
    csv_base_path: Path,
    start: str,
    end: str,
    mode: str | None,
    instrument: str | None,
    source_file_limit: int = 3,
) -> DashboardVisibilityHealth:
    sources: List[DashboardVisibilitySource] = []
    total_rows = 0
    non_empty = 0
    for category in sorted(data.keys()):
        rows = list(data.get(category) or [])
        if not rows:
            continue
        non_empty += 1
        total_rows += len(rows)
        files: List[str] = []
        for row in rows:
            if not isinstance(row, Mapping):
                continue
            src = str(row.get("_source_file") or "").strip()
            if src and src not in files:
                files.append(src)
            if len(files) >= source_file_limit:
                break
        sources.append(DashboardVisibilitySource(category=category, row_count=len(rows), file_count=len(files), sample_files=files))
    db_exists = Path(db_path).exists()
    csv_exists = Path(csv_base_path).exists()
    if total_rows > 0:
        status = "VISIBLE_DATA_AVAILABLE"
        message = f"Dashboard has {total_rows} rows across {non_empty} categories for the active filters."
        likely = "DATA_AVAILABLE_FRONTEND_RENDER_OR_PAGE_ALIAS_ISSUE_IF_SCREEN_IS_BLANK"
        action = "Open /api/summary and /api/dashboard/visibility-health. If these return rows but UI is blank, check browser console for JavaScript render errors and confirm landing page alias resolves to command."
    elif not csv_exists and not db_exists:
        status = "NO_RUNTIME_DATA_PATH_FOUND"
        message = "Dashboard data directory and SQLite DB are missing for this working directory."
        likely = "WRONG_WORKING_DIRECTORY_OR_NO_SCAN_OUTPUT_YET"
        action = "Run from the extracted patch root and confirm data/logs or data/optionedge_ai.db is being written by the same process."
    elif csv_exists or db_exists:
        status = "NO_ROWS_FOR_ACTIVE_FILTERS"
        message = "Data path exists but no rows matched the selected date/mode/symbol filters."
        likely = "FILTER_MISMATCH_OR_WRITER_QUEUE_NOT_FLUSHED"
        action = "Set instrument=ALL and mode=ALL, use today's date, then refresh. Check whether decision_summary/decisions JSONL or CSV files are being written."
    else:
        status = "UNKNOWN_VISIBILITY_STATE"
        message = "Dashboard visibility state could not be determined."
        likely = "UNKNOWN"
        action = "Check browser console and server logs."
    return DashboardVisibilityHealth(
        status=status,
        message=message,
        db_path=str(db_path),
        db_exists=db_exists,
        csv_base_path=str(csv_base_path),
        csv_base_exists=csv_exists,
        total_rows_loaded=total_rows,
        non_empty_categories=non_empty,
        selected_instrument=instrument or "ALL",
        selected_mode=mode or "ALL",
        selected_start=start,
        selected_end=end,
        likely_blank_reason=likely,
        recommended_action=action,
        sources=sources[:50],
    )
