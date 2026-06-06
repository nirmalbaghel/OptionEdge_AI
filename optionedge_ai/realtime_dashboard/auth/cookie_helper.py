"""Secure local-dashboard cookie helpers."""
from __future__ import annotations

from http.cookies import SimpleCookie
from typing import Mapping


def build_auth_cookie_header(
    name: str,
    token: str,
    *,
    max_age_seconds: int,
    secure: bool = False,
    http_only: bool = True,
    same_site: str = "Lax",
) -> str:
    cookie = SimpleCookie()
    cookie[name] = token
    morsel = cookie[name]
    morsel["path"] = "/"
    morsel["max-age"] = str(max(0, int(max_age_seconds)))
    morsel["samesite"] = same_site or "Lax"
    if http_only:
        morsel["httponly"] = True
    if secure:
        morsel["secure"] = True
    return morsel.OutputString()


def build_clear_auth_cookie_header(name: str, *, secure: bool = False, same_site: str = "Lax") -> str:
    return build_auth_cookie_header(name, "", max_age_seconds=0, secure=secure, same_site=same_site)


def read_cookie_value(headers: Mapping[str, str] | object, name: str) -> str:
    raw = ""
    if isinstance(headers, Mapping):
        raw = headers.get("Cookie", "") or headers.get("cookie", "")
    elif hasattr(headers, "get"):
        raw = headers.get("Cookie", "") or headers.get("cookie", "")  # type: ignore[attr-defined]
    if not raw:
        return ""
    cookie = SimpleCookie()
    try:
        cookie.load(raw)
    except Exception:
        return ""
    morsel = cookie.get(name)
    return morsel.value if morsel else ""
