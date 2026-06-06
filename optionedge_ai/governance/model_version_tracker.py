from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Iterable


class ModelVersionTracker:
    """Tracks model/research-code version for decision audit.

    This does not invent a fake model id. It fingerprints available AI/research
    files and falls back to RULE_GOVERNED when no ML model artifact exists.
    """

    def __init__(self, roots: Iterable[str] | None = None) -> None:
        self.roots = [Path(p) for p in (roots or ["optionedge_ai/ai_research", "optionedge_ai/research_validation", "optionedge_ai/strategies"])]

    def version(self) -> str:
        h = hashlib.sha256()
        touched = 0
        for root in self.roots:
            if not root.exists():
                continue
            for path in sorted(root.rglob("*.py")):
                if "__pycache__" in path.parts:
                    continue
                h.update(str(path).encode())
                h.update(path.read_bytes())
                touched += 1
        if touched <= 0:
            return "MODEL_RULE_GOVERNED"
        return f"MODEL_{h.hexdigest()[:16]}"
