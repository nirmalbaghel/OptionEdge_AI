from __future__ import annotations

from typing import Any, Dict


def display_strategy(value: Any) -> str:
    text = str(value or "").strip()
    if not text or text.lower() in {"none", "null", "nan"}:
        return "Blocked before strategy selection"
    return text


def risk_display_fields(risk_snapshot: Any) -> Dict[str, Any]:
    status = str(getattr(risk_snapshot, "status", "") or "").upper()
    out = {"risk_evaluation_status": status or "UNKNOWN"}
    if status == "NOT_EVALUATED":
        out["capital_available_display"] = "NOT_EVALUATED"
        out["capital_available_is_truth"] = False
    else:
        out["capital_available_display"] = getattr(risk_snapshot, "capital_available", None)
        out["capital_available_is_truth"] = True
    return out
