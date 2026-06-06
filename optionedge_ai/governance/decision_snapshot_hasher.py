from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, is_dataclass
from typing import Any, Dict


def _normalise(value: Any) -> Any:
    if is_dataclass(value):
        return _normalise(asdict(value))
    if isinstance(value, dict):
        return {str(k): _normalise(v) for k, v in sorted(value.items(), key=lambda kv: str(kv[0])) if not str(k).startswith('_')}
    if isinstance(value, (list, tuple, set)):
        return [_normalise(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


class DecisionSnapshotHasher:
    """Deterministic hashes for decision and market-input snapshots.

    The hash is intentionally generated from canonical JSON so PAPER and LIVE
    produce the same audit identity for the same decision inputs. It excludes
    Python object memory addresses and unstable private fields.
    """

    def hash_object(self, obj: Any, *, prefix: str = "HASH") -> str:
        payload = json.dumps(_normalise(obj), sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]
        return f"{prefix}_{digest}"

    def hash_decision(self, decision: Any) -> str:
        return self.hash_object(decision, prefix="DECISION")

    def hash_market_inputs(self, decision: Any) -> str:
        market = {
            "instrument": getattr(decision, "instrument", ""),
            "market_snapshot_id": getattr(decision, "market_snapshot_id", ""),
            "option_chain_snapshot_id": getattr(decision, "option_chain_snapshot_id", ""),
            "chart_snapshot": getattr(decision, "chart_snapshot", None),
            "risk_reward": getattr(decision, "risk_reward", None),
            "execution_plan": getattr(decision, "execution_plan", None),
        }
        return self.hash_object(market, prefix="MARKET")
