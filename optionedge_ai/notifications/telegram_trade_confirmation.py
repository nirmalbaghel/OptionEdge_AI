from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Tuple

from optionedge_ai.contracts.enums import TradingMode
from optionedge_ai.notifications.telegram_trade_preview_engine import TelegramTradePreviewEngine

_PLACEHOLDER_VALUES = {
    "",
    "PUT_YOUR_TELEGRAM_BOT_TOKEN_HERE",
    "PUT_YOUR_TELEGRAM_CHAT_ID_HERE",
    "YOUR_BOT_TOKEN",
    "YOUR_CHAT_ID",
}


def _is_real_value(value: Any) -> bool:
    return str(value or "").strip() not in _PLACEHOLDER_VALUES


def _enum_value(value: Any) -> str:
    return str(getattr(value, "value", value) or "")


@dataclass(frozen=True)
class TelegramTradeConfirmationResult:
    approved: bool
    status: str
    reason: str
    decision_id: str = ""
    instrument: str = ""
    strategy: str = ""
    mode: str = ""
    requested_at: str = field(default_factory=lambda: datetime.now().isoformat())
    responded_at: str = ""
    response_text: str = ""
    responder: str = ""
    message_id: str = ""
    raw_update_id: str = ""
    timeout_seconds: float = 0.0
    config_enabled: bool = False
    telegram_attempted: bool = False
    telegram_success: bool = False
    fail_open: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return dict(self.__dict__)


class TelegramTradeConfirmationGate:
    """Blocking YES/NO approval gate before PAPER/LIVE execution.

    This gate intentionally sits after all strategy/risk/capital gates and before
    ExecutionRouter.execute(). It supports Telegram inline buttons and simple text
    replies. Default behavior is fail-closed: if confirmation is enabled and the
    user does not approve, no order is executed in either PAPER or LIVE mode.
    """

    def __init__(self, settings: Any, *, logger: Any = None) -> None:
        self.settings = settings
        self.logger = logger
        self.cfg = self._resolve_config()
        self.state_path = Path(str(self.cfg.get("state_path", "data/state/telegram_confirmation_state.json")))
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.preview = TelegramTradePreviewEngine(settings)

    def is_enabled_for_mode(self, mode: Any) -> bool:
        if not bool(self.cfg.get("enabled", False)):
            return False
        mode_value = _enum_value(mode).upper()
        apply_modes = {str(x).upper() for x in (self.cfg.get("apply_modes") or ["PAPER", "LIVE"])}
        return mode_value in apply_modes

    def request_approval(self, decision: Any, plan: Any, capital_decision: Any = None) -> TelegramTradeConfirmationResult:
        mode = getattr(plan, "mode", "")
        mode_value = _enum_value(mode).upper()
        decision_id = str(getattr(decision, "decision_id", getattr(plan, "decision_id", "")) or "")
        instrument = str(getattr(decision, "instrument", getattr(plan, "instrument", "UNKNOWN")) or "UNKNOWN")
        strategy = str(getattr(decision, "selected_strategy", getattr(plan, "strategy_name", "UNKNOWN")) or getattr(plan, "strategy_name", "UNKNOWN"))
        timeout_seconds = float(self.cfg.get("timeout_seconds", 90))
        fail_open = bool(self.cfg.get("fail_open_when_telegram_unavailable", False))

        if not self.is_enabled_for_mode(mode_value):
            return TelegramTradeConfirmationResult(
                approved=True,
                status="BYPASSED_DISABLED_OR_MODE_NOT_APPLICABLE",
                reason="Telegram trade confirmation is disabled for this mode.",
                decision_id=decision_id,
                instrument=instrument,
                strategy=strategy,
                mode=mode_value,
                timeout_seconds=timeout_seconds,
                config_enabled=bool(self.cfg.get("enabled", False)),
            )

        token = str(self.cfg.get("bot_token", "") or "").strip()
        chat_id = str(self.cfg.get("chat_id", "") or "").strip()
        if not _is_real_value(token) or not _is_real_value(chat_id):
            return TelegramTradeConfirmationResult(
                approved=fail_open,
                status="TELEGRAM_CONFIG_MISSING" if not fail_open else "BYPASSED_TELEGRAM_CONFIG_MISSING_FAIL_OPEN",
                reason="Telegram trade confirmation is enabled but bot_token/chat_id is missing or placeholder.",
                decision_id=decision_id,
                instrument=instrument,
                strategy=strategy,
                mode=mode_value,
                timeout_seconds=timeout_seconds,
                config_enabled=True,
                fail_open=fail_open,
            )

        requested_at = datetime.now().isoformat()
        send_ok, message_id, send_reason = self._send_confirmation_message(token, chat_id, decision, plan, capital_decision)
        if not send_ok:
            return TelegramTradeConfirmationResult(
                approved=fail_open,
                status="TELEGRAM_CONFIRMATION_SEND_FAILED" if not fail_open else "BYPASSED_CONFIRMATION_SEND_FAILED_FAIL_OPEN",
                reason=send_reason,
                decision_id=decision_id,
                instrument=instrument,
                strategy=strategy,
                mode=mode_value,
                requested_at=requested_at,
                message_id=message_id,
                timeout_seconds=timeout_seconds,
                config_enabled=True,
                telegram_attempted=True,
                telegram_success=False,
                fail_open=fail_open,
            )

        approved, status, reason, update_meta = self._wait_for_response(token, chat_id, decision_id, timeout_seconds)
        return TelegramTradeConfirmationResult(
            approved=approved,
            status=status,
            reason=reason,
            decision_id=decision_id,
            instrument=instrument,
            strategy=strategy,
            mode=mode_value,
            requested_at=requested_at,
            responded_at=update_meta.get("responded_at", ""),
            response_text=update_meta.get("response_text", ""),
            responder=update_meta.get("responder", ""),
            message_id=str(message_id or update_meta.get("message_id", "")),
            raw_update_id=str(update_meta.get("update_id", "")),
            timeout_seconds=timeout_seconds,
            config_enabled=True,
            telegram_attempted=True,
            telegram_success=True,
            fail_open=fail_open,
        )

    def _resolve_config(self) -> Dict[str, Any]:
        notifications = self.settings.get("notifications", {}) or {}
        nested_telegram = dict((notifications.get("telegram", {}) or {}))
        legacy_telegram = dict((self.settings.get("telegram", {}) or {}))
        confirmation = dict((self.settings.get("trade_confirmation", {}) or {}))
        nested_confirmation = dict((nested_telegram.get("trade_confirmation", {}) or {}))
        legacy_confirmation = dict((legacy_telegram.get("trade_confirmation", {}) or {}))

        token = nested_telegram.get("bot_token")
        chat_id = nested_telegram.get("chat_id")
        if not (_is_real_value(token) and _is_real_value(chat_id)) and (_is_real_value(legacy_telegram.get("bot_token")) and _is_real_value(legacy_telegram.get("chat_id"))):
            token = legacy_telegram.get("bot_token")
            chat_id = legacy_telegram.get("chat_id")

        merged = {
            "enabled": False,
            "apply_modes": ["PAPER", "LIVE"],
            "timeout_seconds": 90,
            "poll_interval_seconds": 2,
            "default_action_on_timeout": "REJECT",
            "fail_open_when_telegram_unavailable": False,
            "allow_text_reply": True,
            "enable_inline_buttons": True,
            "state_path": "data/state/telegram_confirmation_state.json",
            "bot_token": token,
            "chat_id": chat_id,
        }
        merged.update(confirmation)
        merged.update(nested_confirmation)
        merged.update(legacy_confirmation)
        # Also support flat keys under notifications.telegram for convenience.
        for key in (
            "require_trade_confirmation", "confirmation_enabled", "trade_confirmation_enabled",
            "confirmation_timeout_seconds", "confirmation_apply_modes"
        ):
            if key in nested_telegram:
                merged[key] = nested_telegram[key]
            if key in legacy_telegram:
                merged[key] = legacy_telegram[key]

        if "require_trade_confirmation" in merged:
            merged["enabled"] = bool(merged["require_trade_confirmation"])
        if "confirmation_enabled" in merged:
            merged["enabled"] = bool(merged["confirmation_enabled"])
        if "trade_confirmation_enabled" in merged:
            merged["enabled"] = bool(merged["trade_confirmation_enabled"])
        if "confirmation_timeout_seconds" in merged:
            merged["timeout_seconds"] = float(merged["confirmation_timeout_seconds"])
        if "confirmation_apply_modes" in merged:
            merged["apply_modes"] = merged["confirmation_apply_modes"]
        return merged

    def _send_confirmation_message(self, token: str, chat_id: str, decision: Any, plan: Any, capital_decision: Any = None) -> Tuple[bool, str, str]:
        decision_id = str(getattr(decision, "decision_id", getattr(plan, "decision_id", "")) or "")
        instrument = str(getattr(plan, "instrument", getattr(decision, "instrument", "UNKNOWN")) or "UNKNOWN")
        strategy = str(getattr(plan, "strategy_name", getattr(decision, "selected_strategy", "UNKNOWN")) or "UNKNOWN")
        mode = _enum_value(getattr(plan, "mode", "UNKNOWN"))
        order_type = _enum_value(getattr(plan, "order_type", ""))
        product = str(getattr(plan, "product", ""))
        final_score = getattr(decision, "final_score", "")
        quality = (getattr(decision, "decision_intelligence", {}) or {}).get("trade_intelligence_pre_score") or (getattr(decision, "decision_intelligence", {}) or {}).get("trade_quality_score")
        cap_required = getattr(capital_decision, "required_capital", "") if capital_decision is not None else ""
        cap_allowed = getattr(capital_decision, "allowed_capital_per_trade", "") if capital_decision is not None else ""
        legs = self._format_legs(getattr(plan, "legs", []) or [])
        rr = getattr(getattr(plan, "risk_reward", None), "rr_ratio", "")
        entry = getattr(plan, "entry", None)
        entry_price = getattr(entry, "price", "") if entry is not None else ""
        sl = getattr(getattr(plan, "exit_plan", None), "stop_loss", "")
        target = getattr(getattr(plan, "exit_plan", None), "target", "")
        timeout = float(self.cfg.get("timeout_seconds", 90))
        preview_text = self.preview.build_text(decision, plan, capital_decision)
        text = (
            "⚠️ OptionEdge_AI Trade Approval Required\n"
            f"Decision ID: {decision_id}\n\n"
            f"{preview_text}\n\n"
            f"Reply YES {decision_id} to execute or NO {decision_id} to reject.\n"
            f"Timeout: {int(timeout)} seconds. Default: {str(self.cfg.get('default_action_on_timeout','REJECT')).upper()}."
        )
        payload: Dict[str, Any] = {"chat_id": chat_id, "text": text, "disable_web_page_preview": True}
        if bool(self.cfg.get("enable_inline_buttons", True)):
            payload["reply_markup"] = json.dumps({
                "inline_keyboard": [[
                    {"text": "✅ YES - Execute", "callback_data": f"OE_CONFIRM|{decision_id}|YES"},
                    {"text": "❌ NO - Reject", "callback_data": f"OE_CONFIRM|{decision_id}|NO"},
                ]]
            })
        try:
            self.preview.maybe_send_preview_image(token, chat_id, decision, plan)
        except Exception:
            pass
        ok, body, code = self._api_post(token, "sendMessage", payload)
        if ok:
            try:
                parsed = json.loads(body)
                message_id = str(((parsed.get("result") or {}).get("message_id")) or "")
            except Exception:
                message_id = ""
            return True, message_id, "confirmation_message_sent"
        return False, "", f"sendMessage failed code={code} body={body[:300]}"

    def _wait_for_response(self, token: str, chat_id: str, decision_id: str, timeout_seconds: float) -> Tuple[bool, str, str, Dict[str, Any]]:
        deadline = time.monotonic() + max(1.0, timeout_seconds)
        poll = max(0.5, float(self.cfg.get("poll_interval_seconds", 2)))
        default_action = str(self.cfg.get("default_action_on_timeout", "REJECT") or "REJECT").upper()
        state = self._load_state()
        offset = int(state.get("last_update_id", 0) or 0) + 1
        while time.monotonic() < deadline:
            remaining = max(1, min(int(poll), int(deadline - time.monotonic())))
            ok, body, code = self._api_get(token, "getUpdates", {"offset": offset, "timeout": remaining, "allowed_updates": json.dumps(["message", "callback_query"])})
            if not ok:
                time.sleep(min(poll, 2))
                continue
            try:
                parsed = json.loads(body)
                updates = parsed.get("result", []) if parsed.get("ok") else []
            except Exception:
                updates = []
            for update in updates:
                update_id = int(update.get("update_id", 0) or 0)
                offset = max(offset, update_id + 1)
                self._save_state({"last_update_id": update_id, "updated_at": datetime.now().isoformat()})
                action, meta = self._extract_action(update, chat_id, decision_id)
                if not action:
                    continue
                if meta.get("callback_query_id"):
                    self._api_post(token, "answerCallbackQuery", {"callback_query_id": meta["callback_query_id"], "text": f"OptionEdge_AI received {action}."})
                if action == "YES":
                    return True, "APPROVED_BY_TELEGRAM", "User approved trade execution from Telegram.", meta
                if action == "NO":
                    return False, "REJECTED_BY_TELEGRAM", "User rejected trade execution from Telegram.", meta
            time.sleep(min(poll, 2))
        approved = default_action in {"APPROVE", "YES", "EXECUTE"}
        return approved, ("TIMEOUT_APPROVED_BY_CONFIG" if approved else "TIMEOUT_REJECTED"), f"No Telegram approval received within {timeout_seconds} seconds.", {"responded_at": "", "response_text": "TIMEOUT"}

    def _extract_action(self, update: Dict[str, Any], chat_id: str, decision_id: str) -> Tuple[str, Dict[str, Any]]:
        cb = update.get("callback_query") or {}
        if cb:
            data = str(cb.get("data") or "")
            parts = data.split("|")
            if len(parts) == 3 and parts[0] == "OE_CONFIRM" and parts[1] == decision_id and parts[2].upper() in {"YES", "NO"}:
                msg = cb.get("message") or {}
                chat = msg.get("chat") or {}
                if str(chat.get("id")) != str(chat_id):
                    return "", {}
                user = cb.get("from") or {}
                return parts[2].upper(), {
                    "responded_at": datetime.now().isoformat(),
                    "response_text": data,
                    "responder": str(user.get("username") or user.get("first_name") or user.get("id") or ""),
                    "message_id": str(msg.get("message_id") or ""),
                    "update_id": str(update.get("update_id") or ""),
                    "callback_query_id": str(cb.get("id") or ""),
                }
        if not bool(self.cfg.get("allow_text_reply", True)):
            return "", {}
        msg = update.get("message") or {}
        if msg:
            chat = msg.get("chat") or {}
            if str(chat.get("id")) != str(chat_id):
                return "", {}
            text = str(msg.get("text") or "").strip()
            upper = text.upper()
            tokens = upper.replace("/", " ").replace("-", " ").split()
            if not tokens:
                return "", {}
            action = ""
            if tokens[0] in {"YES", "Y", "APPROVE", "EXECUTE"}:
                action = "YES"
            elif tokens[0] in {"NO", "N", "REJECT", "CANCEL"}:
                action = "NO"
            if action and (decision_id.upper() in upper or not bool(self.cfg.get("require_decision_id_in_text_reply", True))):
                user = msg.get("from") or {}
                return action, {
                    "responded_at": datetime.now().isoformat(),
                    "response_text": text,
                    "responder": str(user.get("username") or user.get("first_name") or user.get("id") or ""),
                    "message_id": str(msg.get("message_id") or ""),
                    "update_id": str(update.get("update_id") or ""),
                }
        return "", {}

    def _format_legs(self, legs: List[Any]) -> str:
        if not legs:
            return "- No legs available"
        rows = []
        for leg in legs[:6]:
            rows.append(
                f"- {_enum_value(getattr(leg, 'transaction', ''))} {getattr(leg, 'quantity', '')}x "
                f"{getattr(leg, 'tradingsymbol', None) or getattr(leg, 'symbol_hint', '')} "
                f"@ {getattr(leg, 'price', '')}"
            )
        if len(legs) > 6:
            rows.append(f"- ... plus {len(legs)-6} more legs")
        return "\n".join(rows)

    def _api_post(self, token: str, method: str, payload: Dict[str, Any]) -> Tuple[bool, str, int]:
        try:
            url = f"https://api.telegram.org/bot{token}/{method}"
            data = urllib.parse.urlencode(payload).encode("utf-8")
            req = urllib.request.Request(url, data=data, method="POST")
            ssl_context = build_telegram_ssl_context(self.cfg)
            with urllib.request.urlopen(req, timeout=float(self.cfg.get("http_timeout_seconds", 8)), context=ssl_context) as resp:
                body = resp.read().decode("utf-8", errors="replace")
                code = int(resp.status)
            try:
                parsed = json.loads(body)
                return 200 <= code < 300 and bool(parsed.get("ok", False)), body, code
            except Exception:
                return 200 <= code < 300, body, code
        except Exception as exc:
            return False, repr(exc), 0

    def _api_get(self, token: str, method: str, params: Dict[str, Any]) -> Tuple[bool, str, int]:
        try:
            url = f"https://api.telegram.org/bot{token}/{method}?{urllib.parse.urlencode(params)}"
            req = urllib.request.Request(url, method="GET")
            ssl_context = build_telegram_ssl_context(self.cfg)
            with urllib.request.urlopen(req, timeout=float(self.cfg.get("http_timeout_seconds", 8)) + float(params.get("timeout", 0)), context=ssl_context) as resp:
                body = resp.read().decode("utf-8", errors="replace")
                code = int(resp.status)
            try:
                parsed = json.loads(body)
                return 200 <= code < 300 and bool(parsed.get("ok", False)), body, code
            except Exception:
                return 200 <= code < 300, body, code
        except Exception as exc:
            return False, repr(exc), 0

    def _load_state(self) -> Dict[str, Any]:
        try:
            if self.state_path.exists():
                return json.loads(self.state_path.read_text(encoding="utf-8"))
        except Exception:
            pass
        return {}

    def _save_state(self, state: Dict[str, Any]) -> None:
        try:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            self.state_path.write_text(json.dumps(state, indent=2), encoding="utf-8")
        except Exception:
            pass
