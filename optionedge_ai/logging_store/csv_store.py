from __future__ import annotations
import csv, json, threading
from pathlib import Path
from optionedge_ai.unified_truth import UnifiedTimeAuthority
from typing import Dict, Any, List

class CsvStore:
    """Append-only CSV store with schema-drift protection and hot-path header cache.

    v11.28.82 root fix:
    - Previous writer read the entire CSV file on every append just to discover
      headers. With parallel symbol scanning and many decision/dashboard rows,
      this made DECISION_SUMMARY_LOGGING block the market scan.
    - The writer now caches per-file headers, reads only the header row for the
      common path, and rewrites the file only when a genuinely new column appears.
    - LogRouter still serializes writes through a single writer/lock, but this
      class is guarded too so direct future use remains safe.
    """
    def __init__(self, base_path: str):
        self.base = Path(base_path)
        self.base.mkdir(parents=True, exist_ok=True)
        self.time_authority = UnifiedTimeAuthority()
        self._header_cache: Dict[Path, List[str]] = {}
        self._lock = threading.RLock()

    def append(self, category: str, record: Dict[str, Any]) -> Path:
        day = self.time_authority.today_str()
        folder = self.base / category
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{category}_{day}.csv"
        flat = self._flatten(record)
        self._append_with_union_header(path, flat)
        return path

    def _append_with_union_header(self, path: Path, row: Dict[str, Any]) -> None:
        with self._lock:
            if not path.exists() or path.stat().st_size == 0:
                fields = list(row.keys())
                self._header_cache[path] = fields
                with path.open('w', newline='', encoding='utf-8') as f:
                    writer = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
                    writer.writeheader()
                    writer.writerow(row)
                return

            old_fields = self._header_cache.get(path)
            if old_fields is None:
                old_fields = self._read_header_only(path)
                self._header_cache[path] = old_fields

            missing = [key for key in row.keys() if key not in old_fields]
            if not missing:
                with path.open('a', newline='', encoding='utf-8') as f:
                    writer = csv.DictWriter(f, fieldnames=old_fields, extrasaction='ignore')
                    writer.writerow(row)
                return

            # Rare schema evolution path. Rewriting is unavoidable for CSV when a
            # new column appears, but it should no longer happen on every row.
            new_fields = list(old_fields) + missing
            backup = path.with_suffix(path.suffix + '.schema_backup')
            if not backup.exists():
                try:
                    backup.write_text(path.read_text(encoding='utf-8'), encoding='utf-8')
                except Exception:
                    pass
            with path.open('r', newline='', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                old_rows = list(reader)
            with path.open('w', newline='', encoding='utf-8') as f:
                writer = csv.DictWriter(f, fieldnames=new_fields, extrasaction='ignore')
                writer.writeheader()
                for old in old_rows:
                    writer.writerow(old)
                writer.writerow(row)
            self._header_cache[path] = new_fields

    def _read_header_only(self, path: Path) -> List[str]:
        try:
            with path.open('r', newline='', encoding='utf-8') as f:
                reader = csv.reader(f)
                return list(next(reader, []))
        except Exception:
            return []

    def _flatten(self, d: Dict[str, Any], prefix: str = '') -> Dict[str, Any]:
        out = {}
        for k, v in d.items():
            key = f"{prefix}{k}" if not prefix else f"{prefix}.{k}"
            if isinstance(v, dict):
                out.update(self._flatten(v, key))
            elif isinstance(v, (list, tuple)):
                out[key] = json.dumps(v, default=str, ensure_ascii=False)
            else:
                out[key] = v
        return out
