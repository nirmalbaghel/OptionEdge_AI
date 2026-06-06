from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List
from optionedge_ai.contracts.models import SCHEMA_VERSION

@dataclass(frozen=True)
class LiveReadinessChecklistResult:
    schema_version: str
    timestamp: str
    status: str
    score: float
    passed: List[str] = field(default_factory=list)
    failed: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

class LiveReadinessChecklist:
    """Dashboard-friendly readiness checklist for going live."""
    REQUIRED = [
        'symbol_resolution_failures_zero', 'margin_unknown_failures_zero', 'broker_desync_zero',
        'kill_switch_tested', 'manual_override_tested', 'emergency_squareoff_tested',
        'partial_exit_tested', 'trailing_stop_tested', 'paper_pnl_stable', 'execution_logs_complete',
        'telegram_alerts_working', 'dashboard_live', 'zerodha_token_refresh_process_clear'
    ]
    def __init__(self, settings: Any): self.settings = settings
    def evaluate(self, evidence: Dict[str, Any] | None = None) -> LiveReadinessChecklistResult:
        evidence = evidence or {}
        passed, failed, warnings = [], [], []
        for item in self.REQUIRED:
            val = evidence.get(item, self.settings.get(f'live_readiness.evidence.{item}', False))
            (passed if bool(val) else failed).append(item)
        if not bool(self.settings.get('execution.allow_real_orders', False)):
            warnings.append('allow_real_orders_false_live_orders_blocked')
        score = round(len(passed) / len(self.REQUIRED) * 100.0, 2)
        return LiveReadinessChecklistResult(SCHEMA_VERSION, datetime.now().isoformat(), 'LIVE_READY' if not failed else 'NOT_LIVE_READY', score, passed, failed, warnings, {'required_count': len(self.REQUIRED)})
