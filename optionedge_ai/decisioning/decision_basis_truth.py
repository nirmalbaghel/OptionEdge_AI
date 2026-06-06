from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Dict, List


@dataclass(frozen=True)
class DecisionBasisTruth:
    analysis_mode: str = "FAST_PATH"
    deep_matrix_status: str = "QUEUED_NOT_USED_FOR_EXECUTION"
    ai_shadow_status: str = "SKIPPED_HOT_PATH"
    execution_decision_basis: str = "FAST_PATH_ONLY"
    skipped_intelligence_layers: List[str] = field(default_factory=list)
    intelligence_layer_status_map: Dict[str, Any] = field(default_factory=dict)
    operator_visibility_message: str = ""
    confidence_impact: str = "NONE"
    created_at: str = ""
    schema_version: str = "v11_28_141"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def build_decision_basis_truth(*, ai_shadow_used: bool = False, deep_matrix_used: bool = False, data_truth_only: bool = False, timeout_not_evaluated: bool = False) -> DecisionBasisTruth:
    if timeout_not_evaluated:
        mode = "NOT_EVALUATED"
        basis = "NOT_EVALUATED_DUE_TO_TIMEOUT"
    elif data_truth_only:
        mode = "DATA_TRUTH_ONLY"
        basis = "DATA_TRUTH_ONLY"
    elif deep_matrix_used:
        mode = "FULL"
        basis = "FULL_ANALYSIS"
    else:
        mode = "FAST_PATH"
        basis = "FAST_PATH_ONLY"
    deep_status = "USED" if deep_matrix_used else "QUEUED_NOT_USED_FOR_EXECUTION"
    ai_status = "USED_FOR_RESEARCH_ONLY" if ai_shadow_used else "SKIPPED_HOT_PATH"
    skipped = []
    if not deep_matrix_used:
        skipped.append("DEEP_MATRIX_NOT_USED_FOR_EXECUTION")
    if not ai_shadow_used:
        skipped.append("AI_SHADOW_SKIPPED_HOT_PATH")
    msg = f"Execution basis={basis}; deep_matrix={deep_status}; ai_shadow={ai_status}."
    return DecisionBasisTruth(
        analysis_mode=mode,
        deep_matrix_status=deep_status,
        ai_shadow_status=ai_status,
        execution_decision_basis=basis,
        skipped_intelligence_layers=skipped,
        intelligence_layer_status_map={"deep_matrix": deep_status, "ai_shadow": ai_status},
        operator_visibility_message=msg,
        confidence_impact="REDUCED" if skipped and mode != "FULL" else "NONE",
        created_at=datetime.now().isoformat(),
    )
