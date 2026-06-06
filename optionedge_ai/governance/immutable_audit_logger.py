from __future__ import annotations

import csv
import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable


class ImmutableAuditLogger:
    """Append-only hash-chained audit log.

    The audit file is not a security boundary by itself, but hash chaining makes
    accidental or casual row edits visible. Every row stores previous_row_hash
    and row_hash so external review can verify continuity.
    """

    def __init__(self, base_path: str = "data/logs/governance_audit") -> None:
        self.base = Path(base_path)
        self.base.mkdir(parents=True, exist_ok=True)
        self.path = self.base / "governance_audit.csv"

    def append(self, record: Dict[str, Any]) -> Dict[str, Any]:
        row = dict(record)
        row.setdefault("timestamp", datetime.now().isoformat(timespec="seconds"))
        row["previous_row_hash"] = self._last_hash()
        row["row_hash"] = self._hash_row(row)
        write_header = not self.path.exists()
        fieldnames = self._fieldnames(row)
        with self.path.open("a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
            if write_header:
                writer.writeheader()
            writer.writerow({k: self._flatten(row.get(k, "")) for k in fieldnames})
        return row

    def _fieldnames(self, row: Dict[str, Any]) -> list[str]:
        preferred = ["timestamp", "stage", "instrument", "mode", "strategy", "status", "approved", "algo_id", "order_tag", "decision_id", "trade_id", "broker_order_id", "config_version", "model_version", "decision_snapshot_hash", "input_market_data_hash", "risk_approval_id", "previous_row_hash", "row_hash", "plain_english_summary", "next_action"]
        keys = list(preferred)
        for k in row.keys():
            if k not in keys:
                keys.append(k)
        if self.path.exists():
            try:
                with self.path.open("r", newline="", encoding="utf-8") as f:
                    existing = next(csv.reader(f), [])
                for k in existing:
                    if k not in keys:
                        keys.append(k)
            except Exception:
                pass
        return keys

    def _last_hash(self) -> str:
        if not self.path.exists():
            return "GENESIS"
        try:
            with self.path.open("r", newline="", encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
            return rows[-1].get("row_hash") if rows else "GENESIS"
        except Exception:
            return "UNREADABLE_PREVIOUS_HASH"

    def _hash_row(self, row: Dict[str, Any]) -> str:
        payload = json.dumps({k: self._flatten(v) for k, v in sorted(row.items()) if k != "row_hash"}, sort_keys=True, ensure_ascii=False, default=str)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def _flatten(self, value: Any) -> Any:
        if value is None:
            return ""
        if isinstance(value, (str, int, float, bool)):
            return value
        return json.dumps(value, ensure_ascii=False, default=str)
