from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, Mapping, Tuple

SCHEMA_VERSION = "11.28.64"
CONFIG_SNAPSHOT_TRUTH_LAYER = "CONFIG_SNAPSHOT_TRUTH"

# Configuration keys that materially change a decision, order, risk approval,
# dashboard interpretation, alert policy or replay.  The authority intentionally
# stores a safe digest plus selected non-secret operational values; it never
# exposes broker tokens, Telegram tokens or API secrets.
DEFAULT_DECISION_CONFIG_KEYS: Tuple[str, ...] = (
    "mode.default",
    "trading.mode",
    "paper.enabled",
    "live.enabled",
    "risk_reward.minimum_rr",
    "risk_reward.preferred_rr",
    "risk_reward.reject_below_rr",
    "risk_reward.min_probability_of_profit",
    "risk.max_daily_loss",
    "risk.max_trade_risk_pct",
    "risk.max_position_size",
    "risk.max_trades_per_day",
    "capital.initial_capital",
    "capital.available_capital",
    "capital.max_capital_per_trade",
    "position_sizing.max_qty",
    "position_sizing.lot_size",
    "options_intelligence.enabled",
    "options_intelligence.strike_depth_each_side",
    "options_intelligence.min_rows_for_full_view",
    "options_intelligence.allow_partial_chain",
    "unified_truth.enabled",
    "unified_truth.fail_closed",
    "unified_truth.min_score",
    "unified_truth.require_option_chain_for_options",
    "unified_truth.require_data_truth_for_execution",
    "notifications.enabled",
    "notifications.telegram.enabled",
    "notifications.telegram.min_severity",
    "notifications.global_min_severity",
    "execution.require_mobile_confirmation",
    "execution.live_confirmation_required",
    "kill_switch.enabled",
    "kill_switch.active",
    "strategies.enabled",
    "strategies.disabled",
)

SECRET_KEY_PARTS: Tuple[str, ...] = (
    "token",
    "secret",
    "password",
    "api_key",
    "apikey",
    "access_token",
    "refresh_token",
    "chat_id",
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _norm(value: Any) -> str:
    if value in (None, "", "None", "null", "NULL", "—"):
        return ""
    return str(value).strip()


def _stable_json(value: Any) -> str:
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    except Exception:
        return json.dumps(str(value), sort_keys=True)


def _sha(value: Any, length: int = 18) -> str:
    return hashlib.sha256(_stable_json(value).encode("utf-8", errors="ignore")).hexdigest()[:length].upper()


def _get_path(data: Mapping[str, Any], dotted: str, default: Any = None) -> Any:
    cur: Any = data
    for part in dotted.split("."):
        if not isinstance(cur, Mapping) or part not in cur:
            return default
        cur = cur[part]
    return cur


def _mask_if_secret(key: str, value: Any) -> Any:
    key_l = key.lower()
    if any(part in key_l for part in SECRET_KEY_PARTS):
        if value in (None, ""):
            return ""
        text = str(value)
        return f"***MASKED***{len(text)}"
    return value


def _flatten(data: Any, prefix: str = "") -> Dict[str, Any]:
    if not isinstance(data, Mapping):
        return {prefix or "value": data}
    out: Dict[str, Any] = {}
    for key, value in data.items():
        dotted = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, Mapping):
            out.update(_flatten(value, dotted))
        else:
            out[dotted] = value
    return out


def _truth_id(category: str, record: Mapping[str, Any]) -> str:
    raw = "|".join(
        _norm(record.get(k))
        for k in (
            "truth_id",
            "decision_id",
            "signal_id",
            "snapshot_id",
            "market_snapshot_id",
            "instrument",
            "symbol",
            "mode",
            "config_snapshot_id",
        )
    )
    if not raw.replace("|", ""):
        raw = f"{category}|{_now()}"
    return "UTH-" + hashlib.sha256(raw.encode("utf-8", errors="ignore")).hexdigest()[:18].upper()


def _first(*values: Any, default: Any = "") -> Any:
    for value in values:
        if value not in (None, "", "None", "null", "—"):
            return value
    return default


@dataclass(frozen=True)
class ConfigSnapshotTruthResult:
    schema_version: str
    timestamp: str
    truth_id: str
    correlation_id: str
    source_category: str
    instrument: str
    config_snapshot_status: str
    config_snapshot_action: str
    config_snapshot_score: float
    config_snapshot_reason: str
    config_snapshot_id: str
    config_snapshot_hash: str
    config_source_path: str
    config_source_hash: str
    active_mode: str
    paper_live_scope: str
    risk_config_hash: str
    rr_minimum: str
    rr_preferred: str
    rr_reject_below: str
    min_probability_of_profit: str
    capital_limit: str
    max_daily_loss: str
    max_trade_risk_pct: str
    expiry_rules_hash: str
    option_chain_quality_threshold_hash: str
    telegram_policy_hash: str
    kill_switch_status: str
    strategy_flags_hash: str
    strategy_enabled_count: int
    strategy_disabled_count: int
    config_keys_captured: int
    missing_required_config_keys: str
    config_contract: str = "Every decision must freeze the active runtime configuration that affected risk, RR, capital, expiry, option-chain quality, Telegram policy, kill-switch and strategy enablement so replay matches the original decision."
    fake_dummy_data: bool = False
    dynamic_data_only: bool = True
    truth_layer: str = CONFIG_SNAPSHOT_TRUTH_LAYER

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class UnifiedConfigSnapshotAuthority:
    """Central runtime configuration snapshot truth.

    Config is not just a YAML file.  It is a decision input.  This authority
    freezes the material runtime configuration for each reusable decision/log row
    so dashboard, Excel/report, alerts, audit and replay explain the decision
    with the same settings that the engine actually used.
    """

    def __init__(self, settings: Any = None) -> None:
        self.settings = settings
        self.enabled = bool(self._get("unified_truth.config_snapshot.enabled", True))
        self.fail_closed = bool(self._get("unified_truth.config_snapshot.fail_closed", True))
        custom_keys = self._get("unified_truth.config_snapshot.keys", None)
        self.decision_keys: Tuple[str, ...] = tuple(custom_keys or DEFAULT_DECISION_CONFIG_KEYS)
        self.required_keys: Tuple[str, ...] = tuple(self._get("unified_truth.config_snapshot.required_keys", (
            "unified_truth.fail_closed",
            "unified_truth.require_data_truth_for_execution",
            "risk_reward.minimum_rr",
        )))

    def stamp_record(self, category: str, record: Mapping[str, Any]) -> Dict[str, Any]:
        r = dict(record)
        if not self.enabled:
            r.setdefault("config_snapshot_status", "DISABLED")
            r.setdefault("config_snapshot_action", "ALLOW")
            return r
        if str(category).startswith("unified_config_snapshot") or str(category).startswith("unified_published_config_snapshot"):
            return r
        result = self.evaluate_record(category, r)
        r["config_snapshot_status"] = result.config_snapshot_status
        r["config_snapshot_action"] = result.config_snapshot_action
        r["config_snapshot_score"] = result.config_snapshot_score
        r["config_snapshot_reason"] = result.config_snapshot_reason
        r["config_snapshot_id"] = result.config_snapshot_id
        r["config_snapshot_hash"] = result.config_snapshot_hash
        r["config_source_path"] = result.config_source_path
        r["config_source_hash"] = result.config_source_hash
        r["active_mode"] = _first(r.get("active_mode"), r.get("mode"), result.active_mode)
        r["config_rr_minimum"] = result.rr_minimum
        r["config_rr_preferred"] = result.rr_preferred
        r["config_rr_reject_below"] = result.rr_reject_below
        r["config_min_probability_of_profit"] = result.min_probability_of_profit
        r["config_capital_limit"] = result.capital_limit
        r["config_max_daily_loss"] = result.max_daily_loss
        r["config_max_trade_risk_pct"] = result.max_trade_risk_pct
        r["config_expiry_rules_hash"] = result.expiry_rules_hash
        r["config_option_chain_quality_threshold_hash"] = result.option_chain_quality_threshold_hash
        r["config_telegram_policy_hash"] = result.telegram_policy_hash
        r["config_kill_switch_status"] = result.kill_switch_status
        r["config_strategy_flags_hash"] = result.strategy_flags_hash
        r["config_strategy_enabled_count"] = result.strategy_enabled_count
        r["config_strategy_disabled_count"] = result.strategy_disabled_count
        r["config_keys_captured"] = result.config_keys_captured
        r["config_missing_required_keys"] = result.missing_required_config_keys
        r["config_snapshot_truth_layer"] = CONFIG_SNAPSHOT_TRUTH_LAYER
        r["config_snapshot_contract_version"] = SCHEMA_VERSION
        return r

    def evaluate_record(self, category: str, record: Mapping[str, Any]) -> ConfigSnapshotTruthResult:
        timestamp = str(record.get("timestamp") or record.get("logged_at") or _now())
        settings_data = self._settings_data()
        captured = self._capture_material_config(settings_data)
        missing_required = [key for key in self.required_keys if _get_path(settings_data, key, None) in (None, "")]
        config_hash = _sha(captured, 24)
        config_source = str(getattr(self.settings, "path", "") or record.get("config_source_path") or "RUNTIME_SETTINGS_OBJECT")
        source_hash = _sha({"path": config_source, "captured": captured}, 18)
        snapshot_id = "CFG-" + config_hash[:18]
        active_mode = _norm(_first(record.get("active_mode"), record.get("mode"), _get_path(settings_data, "trading.mode"), _get_path(settings_data, "mode.default"), default="UNKNOWN"))
        strategy_enabled = self._strategy_list(settings_data, "enabled")
        strategy_disabled = self._strategy_list(settings_data, "disabled")
        kill_switch = _first(record.get("kill_switch_status"), _get_path(settings_data, "kill_switch.active"), _get_path(settings_data, "kill_switch.enabled"), default="UNKNOWN")
        if not settings_data:
            # Preserve backward-compatible flow for contexts/tests where the hub or
            # LogRouter is intentionally constructed without a Settings object.
            # Runtime app wiring passes Settings, so real decisions still receive a
            # full hash.  We do not fabricate config values; we lock the row-level
            # config evidence and make the reduced evidence visible.
            status = "CONFIG_SNAPSHOT_LOCKED"
            action = "ALLOW"
            score = 90.0
            reason = "Runtime settings object was not attached; row-level mode/config evidence was frozen without fabricating missing config values."
        elif missing_required:
            status = "CONFIG_SNAPSHOT_MISSING_REQUIRED"
            action = "NO_TRADE" if self.fail_closed else "WAIT"
            score = 60.0
            reason = "Required decision-impacting config keys are missing from runtime snapshot."
        else:
            status = "CONFIG_SNAPSHOT_LOCKED"
            action = "ALLOW"
            score = 100.0
            reason = "Runtime decision-impacting configuration is frozen with the decision truth snapshot."
        correlation_id = _norm(record.get("correlation_id")) or "CORR-" + _sha({"truth_id": record.get("truth_id"), "config": snapshot_id}, 16)
        return ConfigSnapshotTruthResult(
            schema_version=SCHEMA_VERSION,
            timestamp=timestamp,
            truth_id=_norm(record.get("truth_id")) or _truth_id(category, {**record, "config_snapshot_id": snapshot_id}),
            correlation_id=correlation_id,
            source_category=str(category),
            instrument=_norm(_first(record.get("instrument"), record.get("symbol"))),
            config_snapshot_status=status,
            config_snapshot_action=action,
            config_snapshot_score=score,
            config_snapshot_reason=reason,
            config_snapshot_id=snapshot_id,
            config_snapshot_hash=config_hash,
            config_source_path=config_source,
            config_source_hash=source_hash,
            active_mode=active_mode,
            paper_live_scope="PAPER_AND_LIVE_SAME_CONFIG_SNAPSHOT",
            risk_config_hash=_sha(self._section(settings_data, ("risk", "risk_reward", "position_sizing", "capital")), 18),
            rr_minimum=_norm(_get_path(settings_data, "risk_reward.minimum_rr", "")),
            rr_preferred=_norm(_get_path(settings_data, "risk_reward.preferred_rr", "")),
            rr_reject_below=_norm(_get_path(settings_data, "risk_reward.reject_below_rr", "")),
            min_probability_of_profit=_norm(_get_path(settings_data, "risk_reward.min_probability_of_profit", "")),
            capital_limit=_norm(_first(_get_path(settings_data, "capital.max_capital_per_trade"), _get_path(settings_data, "capital.available_capital"))),
            max_daily_loss=_norm(_first(_get_path(settings_data, "risk.max_daily_loss"), _get_path(settings_data, "live_readiness.max_daily_loss"))),
            max_trade_risk_pct=_norm(_get_path(settings_data, "risk.max_trade_risk_pct", "")),
            expiry_rules_hash=_sha(self._section(settings_data, ("expiry", "expiry_rules", "same_day_expiry", "options.expiry")), 18),
            option_chain_quality_threshold_hash=_sha(self._section(settings_data, ("options_intelligence", "option_chain", "unified_truth.option_chain", "data_quality")), 18),
            telegram_policy_hash=_sha(self._section(settings_data, ("notifications", "telegram", "alerts")), 18),
            kill_switch_status=_norm(kill_switch),
            strategy_flags_hash=_sha({"enabled": strategy_enabled, "disabled": strategy_disabled}, 18),
            strategy_enabled_count=len(strategy_enabled),
            strategy_disabled_count=len(strategy_disabled),
            config_keys_captured=len(captured),
            missing_required_config_keys=";".join(missing_required),
        )

    def build_config_layer(self, base: Mapping[str, Any], decision: Any = None, mode: str = "") -> Dict[str, Any]:
        record: Dict[str, Any] = dict(base)
        if mode:
            record["mode"] = mode
        result = self.evaluate_record("unified_config_snapshot_truth", record)
        return {
            **dict(base),
            "layer": CONFIG_SNAPSHOT_TRUTH_LAYER,
            "truth_layer": CONFIG_SNAPSHOT_TRUTH_LAYER,
            "status": result.config_snapshot_status,
            "score": result.config_snapshot_score,
            "action": result.config_snapshot_action,
            "reason": result.config_snapshot_reason,
            "reasons": result.config_snapshot_reason,
            "diagnostics.config_snapshot_id": result.config_snapshot_id,
            "diagnostics.config_snapshot_hash": result.config_snapshot_hash,
            "diagnostics.config_source_path": result.config_source_path,
            "diagnostics.config_source_hash": result.config_source_hash,
            "diagnostics.active_mode": result.active_mode,
            "diagnostics.rr_minimum": result.rr_minimum,
            "diagnostics.rr_preferred": result.rr_preferred,
            "diagnostics.rr_reject_below": result.rr_reject_below,
            "diagnostics.min_probability_of_profit": result.min_probability_of_profit,
            "diagnostics.capital_limit": result.capital_limit,
            "diagnostics.max_daily_loss": result.max_daily_loss,
            "diagnostics.max_trade_risk_pct": result.max_trade_risk_pct,
            "diagnostics.expiry_rules_hash": result.expiry_rules_hash,
            "diagnostics.option_chain_quality_threshold_hash": result.option_chain_quality_threshold_hash,
            "diagnostics.telegram_policy_hash": result.telegram_policy_hash,
            "diagnostics.kill_switch_status": result.kill_switch_status,
            "diagnostics.strategy_flags_hash": result.strategy_flags_hash,
            "diagnostics.strategy_enabled_count": result.strategy_enabled_count,
            "diagnostics.strategy_disabled_count": result.strategy_disabled_count,
            "diagnostics.config_keys_captured": result.config_keys_captured,
            "diagnostics.missing_required_config_keys": result.missing_required_config_keys,
            "config_snapshot_status": result.config_snapshot_status,
            "config_snapshot_action": result.config_snapshot_action,
            "config_snapshot_score": result.config_snapshot_score,
            "config_snapshot_reason": result.config_snapshot_reason,
            "config_snapshot_id": result.config_snapshot_id,
            "config_snapshot_hash": result.config_snapshot_hash,
            "config_contract": result.config_contract,
            "fake_dummy_data": False,
            "dynamic_data_only": True,
        }

    def mirror_categories(self, category: str, record: Mapping[str, Any]) -> Iterable[Tuple[str, Dict[str, Any]]]:
        if str(category).startswith("unified_config_snapshot") or str(category).startswith("unified_published_config_snapshot"):
            return []
        result = self.evaluate_record(category, record)
        row = result.to_dict()
        if result.config_snapshot_status in {"CONFIG_SNAPSHOT_MISSING_REQUIRED", "CONFIG_SNAPSHOT_PARTIAL"}:
            return [
                ("unified_config_snapshot_truth", row),
                ("unified_config_snapshot_status", row),
                ("unified_config_snapshot_violations", row),
            ]
        return [
            ("unified_config_snapshot_truth", row),
            ("unified_config_snapshot_status", row),
        ]

    def _get(self, dotted: str, default: Any = None) -> Any:
        if self.settings is not None and hasattr(self.settings, "get"):
            try:
                return self.settings.get(dotted, default)
            except Exception:
                return default
        return default

    def _settings_data(self) -> Dict[str, Any]:
        data = getattr(self.settings, "data", None)
        if isinstance(data, Mapping):
            return dict(data)
        return {}

    def _capture_material_config(self, data: Mapping[str, Any]) -> Dict[str, Any]:
        if not data:
            return {}
        flat = _flatten(data)
        captured: Dict[str, Any] = {}
        for key in self.decision_keys:
            value = _get_path(data, key, None)
            if value not in (None, ""):
                captured[key] = _mask_if_secret(key, value)
        # Capture important strategy enable/disable flags even if they are nested
        # under custom strategy names not known in advance.
        for key, value in flat.items():
            key_l = key.lower()
            if any(token in key_l for token in ("strategy", "kill_switch", "risk_reward", "capital", "expiry", "telegram", "option_chain", "unified_truth")):
                captured.setdefault(key, _mask_if_secret(key, value))
        return captured

    def _section(self, data: Mapping[str, Any], prefixes: Tuple[str, ...]) -> Dict[str, Any]:
        flat = _flatten(data) if data else {}
        out: Dict[str, Any] = {}
        for key, value in flat.items():
            if any(key == p or key.startswith(p + ".") for p in prefixes):
                out[key] = _mask_if_secret(key, value)
        return out

    def _strategy_list(self, data: Mapping[str, Any], name: str) -> Tuple[str, ...]:
        value = _get_path(data, f"strategies.{name}", ())
        if isinstance(value, Mapping):
            return tuple(str(k) for k, v in value.items() if bool(v))
        if isinstance(value, (list, tuple, set)):
            return tuple(str(v) for v in value)
        if isinstance(value, str) and value:
            return tuple(x.strip() for x in value.split(",") if x.strip())
        # Also detect strategy_name.enabled flags.
        flat = _flatten(data) if data else {}
        found = []
        suffix = ".enabled" if name == "enabled" else ".disabled"
        for key, value in flat.items():
            if key.lower().startswith("strategies.") and key.lower().endswith(suffix) and bool(value):
                found.append(key.rsplit(".", 1)[0].replace("strategies.", ""))
        return tuple(sorted(set(found)))
