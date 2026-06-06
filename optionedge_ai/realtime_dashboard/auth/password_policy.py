"""Configurable local-dashboard password policy foundation."""
from __future__ import annotations

import re
from dataclasses import dataclass

from .auth_config import PasswordPolicyConfig


@dataclass(frozen=True)
class PasswordPolicyResult:
    accepted: bool
    reasons: tuple[str, ...] = ()


def validate_password_policy(password: str, username: str = "", policy: PasswordPolicyConfig | None = None) -> PasswordPolicyResult:
    policy = policy or PasswordPolicyConfig()
    reasons: list[str] = []
    pwd = password or ""
    user = (username or "").strip().lower()

    if not pwd:
        reasons.append("Password is required.")
    if len(pwd) < policy.min_length:
        reasons.append(f"Password must be at least {policy.min_length} characters.")
    if pwd.strip().lower() in {"password", "password123", "admin", "admin123", "changeme", "default", "optionedge", "optionedge_ai"}:
        reasons.append("Default or commonly used passwords are not allowed.")
    if user and user in pwd.lower():
        reasons.append("Password must not contain the username.")
    if policy.require_upper and not re.search(r"[A-Z]", pwd):
        reasons.append("Password must include an uppercase letter.")
    if policy.require_lower and not re.search(r"[a-z]", pwd):
        reasons.append("Password must include a lowercase letter.")
    if policy.require_number and not re.search(r"\d", pwd):
        reasons.append("Password must include a number.")
    if policy.require_special and not re.search(r"[^A-Za-z0-9]", pwd):
        reasons.append("Password must include a special character.")

    return PasswordPolicyResult(accepted=not reasons, reasons=tuple(reasons))
