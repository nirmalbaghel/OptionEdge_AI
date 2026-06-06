from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Any, Iterable


def to_dict(obj: Any) -> dict[str, Any]:
    if hasattr(obj, "to_dict"):
        return obj.to_dict()
    if hasattr(obj, "__dataclass_fields__"):
        return asdict(obj)
    if isinstance(obj, dict):
        return obj
    return {}


def is_missing(value: Any) -> bool:
    return value in (None, "", "None", "null", "UNKNOWN", "INSUFFICIENT_DATA", "UNPUBLISHED")


def contains_dummy_value(value: Any) -> bool:
    text = str(value).strip().upper()
    if not text:
        return False
    # ``fake breakout`` / ``fake breakdown`` are legitimate trading terms, not fake data markers.
    legit_market_terms = ("FAKE_BREAKOUT", "FAKE BREAKOUT", "FAKE_BREAKDOWN", "FAKE BREAKDOWN", "FAKEOUT")
    cleaned = text
    for term in legit_market_terms:
        cleaned = cleaned.replace(term, "")
    bad = ("DUMMY", "PLACEHOLDER", "HARDCODED_SAMPLE", "SAMPLE_ONLY", "FAKE_VALUE", "FAKE_DATA")
    return any(token in cleaned for token in bad)


def collect_dummy_paths(value: Any, prefix: str = "root") -> list[str]:
    hits: list[str] = []
    if isinstance(value, dict):
        for k, v in value.items():
            hits.extend(collect_dummy_paths(v, f"{prefix}.{k}"))
    elif isinstance(value, list):
        for idx, v in enumerate(value):
            hits.extend(collect_dummy_paths(v, f"{prefix}[{idx}]"))
    elif contains_dummy_value(value):
        hits.append(prefix)
    return hits


def flatten_keys(rows: Iterable[dict[str, Any]]) -> set[str]:
    keys: set[str] = set()
    for row in rows or []:
        if isinstance(row, dict):
            keys.update(row.keys())
    return keys


def file_contains_any(path: Path, needles: Iterable[str]) -> list[str]:
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return []
    return [n for n in needles if n in text]
