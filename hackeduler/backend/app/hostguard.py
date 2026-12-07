"""Host-header allow-list and rejection of angle brackets in free-text fields."""
from __future__ import annotations

import json
from urllib.parse import urlsplit

from fastapi import Request

from .config import get_settings
from .errors import bad_request

# < and > are refused in every text field of a JSON request, except where they are legitimate: passwords, secrets,
# tokens/keys, and the e-mail template editor (HTML templates).
ANGLE_MESSAGE = "Fields cannot contain the < or > characters."


def _exempt(key: str) -> bool:
    k = str(key).lower()
    return any(w in k for w in ("password", "secret", "token", "api_key")) or k.endswith("_template") or k.startswith("initiation_details") or k == "details"


def _bare(host: str) -> str:
    """Lower-case host without port (IPv6 literals keep their brackets stripped)."""
    h = (host or "").strip().lower()
    if h.startswith("["):
        return h[1:].split("]")[0]
    return h.rsplit(":", 1)[0] if h.count(":") == 1 else h


def allowed_host_set() -> set[str]:
    s = get_settings()
    hosts = {"localhost", "127.0.0.1", "::1"}
    base = urlsplit(s.app_base_url).hostname
    if base:
        hosts.add(base.lower())
    hosts |= {_bare(h) for h in s.allowed_hosts.split(",") if h.strip()}
    if s.environment == "test":
        hosts.add("testserver")
    return hosts


def host_allowed(host_header: str | None) -> bool:
    hosts = allowed_host_set()
    return "*" in hosts or _bare(host_header or "") in hosts


def _has_angle(value) -> bool:
    if isinstance(value, dict):
        return any(_has_angle(v) for k, v in value.items() if not _exempt(k))
    if isinstance(value, list):
        return any(_has_angle(v) for v in value)
    return isinstance(value, str) and ("<" in value or ">" in value)


async def reject_angle_brackets(request: Request) -> None:
    """App-wide dependency: 422 when any text field of a JSON body contains < or >."""
    if request.method not in ("POST", "PUT", "PATCH") or "json" not in request.headers.get("content-type", ""):
        return
    raw = await request.body()
    if not raw or (b"<" not in raw and b">" not in raw and b"\\u003" not in raw.lower()):
        return
    try:
        data = json.loads(raw)
    except ValueError:
        return
    if _has_angle(data):
        raise bad_request(ANGLE_MESSAGE)
