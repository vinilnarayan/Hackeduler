"""Hackie, the read-only chat assistant.

* ``/api/assistant/status`` and ``/api/assistant/ask`` - any signed-in user (requester, engineer, admin). Answers come only from the
  read-only lookups in ``app.assistant.lookups``, run as the signed-in user. Nothing is created, changed or deleted.
* ``/api/admin/assistant`` - administrators: switch the chat on/off, switch the AI model on/off, set provider/address/model/key, test.
"""
from __future__ import annotations

import ipaddress
import logging
import re
from datetime import timedelta
from urllib.parse import urlparse

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..assistant import NAME, ai, lookups, rules
from ..db import get_db
from ..deps import get_current_user, require_admin
from ..errors import ServiceError, bad_request
from ..models import AssistantSettings, AuditLog, User
from ..services import audit, crypto
from ..services.availability import now_utc
from .common import commit

log = logging.getLogger("hackeduler.assistant")
public = APIRouter(prefix="/api/assistant", tags=["assistant"])
admin = APIRouter(prefix="/api/admin/assistant", tags=["assistant"], dependencies=[Depends(require_admin)])

MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/\-]{0,99}$")


def _cfg(db: Session) -> AssistantSettings:
    cfg = db.get(AssistantSettings, 1)
    if cfg is None:
        cfg = AssistantSettings(id=1)
        db.add(cfg)
        db.flush()
    return cfg


# ---------------------------------------------------------------- everyone

class Turn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: str = Field(pattern="^(user|assistant)$")
    text: str = Field(max_length=800)


class AskIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    message: str = Field(min_length=1, max_length=500)
    history: list[Turn] = Field(default_factory=list, max_length=8)
    context: dict | None = None


def _mode(cfg: AssistantSettings) -> str:
    return "ai" if ai.configured(cfg) else "rules"


@public.get("/status")
def status(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    cfg = _cfg(db)
    commit(db)
    role = lookups.role_of(user)
    return {"name": NAME, "enabled": bool(cfg.chat_enabled), "mode": _mode(cfg), "role": role, "suggestions": rules.SUGGESTIONS[role],
            "greeting": f"Hi {user.full_name.split(' ')[0]}! " + rules.HELP[role]}


@public.post("/ask")
def ask(body: AskIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    cfg = _cfg(db)
    if not cfg.chat_enabled:
        raise ServiceError(403, "assistant_disabled", f"{NAME} is switched off.")
    note, mode, result = None, "rules", None
    use_ai = ai.configured(cfg)
    if use_ai and cfg.daily_limit:
        used_today = db.scalar(select(func.count()).select_from(AuditLog).where(
            AuditLog.action == "assistant.ask_ai", AuditLog.actor_id == user.id, AuditLog.created_at >= now_utc() - timedelta(hours=24))) or 0
        if used_today >= cfg.daily_limit:
            use_ai, note = False, "You have reached today's limit for AI answers, so I answered in basic mode."
    if use_ai:
        try:
            text, used = ai.ask(db, user, cfg, body.message, [t.model_dump() for t in body.history])
            srcs = []
            for n in used:
                s = lookups.LOOKUPS[n].source if n in lookups.LOOKUPS else None
                if s and s not in srcs:
                    srcs.append(s)
            result, mode = {"text": text, "table": None, "sources": srcs, "lookups": used, "suggestions": [], "context": None}, "ai"
        except ai.AIError as e:
            log.warning("assistant AI fallback: %s", e)
            note = "The AI model is unavailable right now, so I answered in basic mode."
    if result is None:
        result = rules.answer(db, user, body.message, body.context)
    audit.record(db, "assistant.ask_ai" if mode == "ai" else "assistant.ask", user, entity_type="assistant", entity_id=NAME,
                 reason=body.message[:500], new={"mode": mode, "lookups": result.get("lookups", []), "fallback": bool(note and "unavailable" in note)})
    commit(db)
    return {**result, "mode": mode, "note": note, "name": NAME}


# ---------------------------------------------------------------- admin

class ConfigIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    chat_enabled: bool | None = None
    ai_enabled: bool | None = None
    provider: str | None = Field(default=None, pattern="^(anthropic|openai)$")
    base_url: str | None = Field(default=None, max_length=300)
    model: str | None = Field(default=None, max_length=100)
    api_key: str | None = Field(default=None, max_length=500)
    clear_key: bool | None = None
    daily_limit: int | None = Field(default=None, ge=0, le=1000)
    timeout_seconds: int | None = Field(default=None, ge=5, le=120)


def _config_out(cfg: AssistantSettings) -> dict:
    return {"chat_enabled": bool(cfg.chat_enabled), "ai_enabled": bool(cfg.ai_enabled), "provider": cfg.provider, "base_url": cfg.base_url,
            "model": cfg.model, "has_key": bool(cfg.api_key_encrypted), "key_hint": cfg.api_key_hint, "daily_limit": cfg.daily_limit,
            "timeout_seconds": cfg.timeout_seconds, "ai_ready": ai.configured(cfg), "mode": _mode(cfg), "default_urls": ai.DEFAULT_URLS,
            "last_test_at": cfg.last_test_at, "last_test_ok": cfg.last_test_ok, "last_test_message": cfg.last_test_message}


def _check_url(u: str) -> str:
    u = u.strip().rstrip("/")
    if not u:
        return ""
    p = urlparse(u)
    if p.scheme not in ("http", "https") or not p.hostname or p.username or p.password or " " in u or "?" in u or "#" in u:
        raise bad_request("The server address must look like https://host or http://host:port/v1 (no user name, password or query).")
    host = p.hostname.lower()
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_link_local:
            raise bad_request("That address is not allowed (link-local / cloud metadata addresses are blocked).")
    except ValueError:
        if host in ("metadata.google.internal", "metadata"):
            raise bad_request("That address is not allowed.") from None
    return u


@admin.get("")
def get_config(db: Session = Depends(get_db)) -> dict:
    cfg = _cfg(db)
    out = _config_out(cfg)
    commit(db)
    return out


@admin.put("")
def update_config(body: ConfigIn, admin_user: User = Depends(require_admin), db: Session = Depends(get_db)) -> dict:
    cfg = _cfg(db)
    prev = {k: v for k, v in _config_out(cfg).items() if k not in ("default_urls",)}
    if body.provider is not None:
        cfg.provider = body.provider
    if body.base_url is not None:
        cfg.base_url = _check_url(body.base_url) or None
    if body.model is not None:
        if body.model and not MODEL_RE.match(body.model):
            raise bad_request("The model name can contain letters, digits and . _ : / - only.")
        cfg.model = body.model or None
    if body.clear_key:
        cfg.api_key_encrypted, cfg.api_key_hint = None, None
        cfg.ai_enabled = False
    if body.api_key:
        cfg.api_key_encrypted, cfg.api_key_hint = crypto.encrypt(body.api_key), body.api_key[-4:]
    if body.daily_limit is not None:
        cfg.daily_limit = body.daily_limit
    if body.timeout_seconds is not None:
        cfg.timeout_seconds = body.timeout_seconds
    if body.chat_enabled is not None:
        cfg.chat_enabled = body.chat_enabled
    if body.ai_enabled is not None:
        cfg.ai_enabled = body.ai_enabled
    if cfg.ai_enabled and not (cfg.model and cfg.api_key_encrypted and (cfg.base_url or ai.DEFAULT_URLS.get(cfg.provider))):
        raise bad_request("To switch the AI model on, enter the model name and API key" + (" and the server address." if cfg.provider == "openai" else "."), "ai_not_configured")
    if body.provider is not None or body.base_url is not None or body.model is not None or body.api_key:
        cfg.last_test_at = cfg.last_test_ok = cfg.last_test_message = None          # the old test no longer applies
    new = {k: v for k, v in _config_out(cfg).items() if k not in ("default_urls",)}
    audit.record(db, "integration.assistant_updated", admin_user, entity_type="integration", entity_id="assistant",
                 previous=_scrub(prev), new=_scrub({**new, "key_changed": bool(body.api_key or body.clear_key)}))
    commit(db)
    return _config_out(cfg)


def _scrub(d: dict) -> dict:
    return {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in d.items() if k not in ("key_hint",)}


@admin.post("/test")
def test_connection(admin_user: User = Depends(require_admin), db: Session = Depends(get_db)) -> dict:
    """Send one tiny request with the SAVED settings. Records the result; never returns the key."""
    cfg = _cfg(db)
    try:
        msg, ok = ai.test(cfg), True
    except ai.AIError as e:
        msg, ok = str(e), False
    cfg.last_test_at, cfg.last_test_ok, cfg.last_test_message = now_utc(), ok, msg
    audit.record(db, "integration.assistant_tested", admin_user, entity_type="integration", entity_id="assistant", new={"ok": ok, "message": msg})
    commit(db)
    return {"ok": ok, "message": msg, **_config_out(cfg)}
