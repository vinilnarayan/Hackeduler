"""Spark report feed.

* ``public``: ``POST /api/integrations/spark/reports`` - called by Spark with an API key (no browser session).
* ``admin``: switch, API key and allow-lists, plus the recent calls (Admin > Integrations).

The key is shown once and only its SHA-256 is stored. The feed is OFF until an admin generates a key and turns it on.
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import secrets
import uuid

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..context import client_ip_var
from ..db import get_db
from ..deps import require_admin
from ..errors import ServiceError, bad_request
from ..models import AuditLog, SparkIntegration, User
from ..services import audit, booking_service, reports, settings_service
from ..services.availability import now_utc
from .common import commit

public = APIRouter(prefix="/api/integrations/spark", tags=["integrations"])
admin = APIRouter(prefix="/api/admin/integrations/spark", tags=["integrations"], dependencies=[Depends(require_admin)])

KEY_PREFIX = "hk_spark_"


def _cfg(db: Session) -> SparkIntegration:
    cfg = db.get(SparkIntegration, 1)
    if cfg is None:
        cfg = SparkIntegration(id=1, enabled=False, allowed_ips=[], allowed_hosts=["sharepoint.com"])
        db.add(cfg)
        db.flush()
    return cfg


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def _ip_allowed(ip: str, allowed: list[str]) -> bool:
    if not allowed:
        return True
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(addr in ipaddress.ip_network(n, strict=False) for n in allowed)


def _log(result: str, status: int, **info) -> None:
    """One line per call in the audit log (own transaction, so failures are kept too)."""
    audit.record_detached("spark.call", None, entity_type="spark", entity_id="report-feed",
                          new={"result": result, "status": status, "ip": client_ip_var.get(), **info})


class SparkReportIn(BaseModel):
    booking_id: uuid.UUID
    report_name: str = Field(max_length=40)
    report_url: str = Field(max_length=2000)
    comments: str | None = Field(default=None, max_length=2000)


@public.post("/reports")
def receive_report(body: SparkReportIn, x_api_key: str | None = Header(default=None), db: Session = Depends(get_db)) -> dict:
    cfg = _cfg(db)
    info = {"booking_id": str(body.booking_id), "report_name": body.report_name[:40]}

    def refuse(status: int, code: str, message: str) -> ServiceError:
        _log("rejected", status, code=code, **info)
        return ServiceError(status, code, message)

    if not cfg.enabled:
        raise refuse(403, "integration_disabled", "The Spark report feed is switched off.")
    if not cfg.key_hash or not x_api_key or not hmac.compare_digest(_hash(x_api_key), cfg.key_hash):
        raise refuse(401, "invalid_api_key", "Missing or invalid API key.")
    if not _ip_allowed(client_ip_var.get() or "", list(cfg.allowed_ips or [])):
        raise refuse(403, "ip_not_allowed", "This address is not allowed to call the report feed.")
    try:
        result, b = reports.receive_from_spark(db, cfg, booking_id=body.booking_id, report_name=body.report_name,
                                               report_url=body.report_url, comments=body.comments)
        cfg.key_last_used_at = now_utc()
        commit(db)
    except ServiceError as e:
        db.rollback()
        raise refuse(e.status_code, e.code, e.message) from None
    _log("saved" if result == "saved" else "duplicate", 200, **info, report_type=reports.REPORT_LABELS[b.report_type])
    return {"status": result, "booking_id": str(b.id), "report": reports.REPORT_LABELS[b.report_type]}


class SparkStatusIn(BaseModel):
    booking_id: uuid.UUID
    status: str = Field(max_length=40)
    comments: str | None = Field(default=None, max_length=2000)


@public.post("/bookings/status")
def receive_status(body: SparkStatusIn, x_api_key: str | None = Header(default=None), db: Session = Depends(get_db)) -> dict:
    """Spark: a job is "Ready for Review" -> the booking becomes Completed. Same API key and address list as the report feed."""
    cfg = _cfg(db)
    info = {"call": "status", "booking_id": str(body.booking_id), "report_name": body.status[:40]}

    def refuse(status: int, code: str, message: str) -> ServiceError:
        _log("rejected", status, code=code, **info)
        return ServiceError(status, code, message)

    if not cfg.complete_enabled:
        raise refuse(403, "integration_disabled", "Marking bookings completed from Spark is switched off.")
    if not cfg.key_hash or not x_api_key or not hmac.compare_digest(_hash(x_api_key), cfg.key_hash):
        raise refuse(401, "invalid_api_key", "Missing or invalid API key.")
    if not _ip_allowed(client_ip_var.get() or "", list(cfg.allowed_ips or [])):
        raise refuse(403, "ip_not_allowed", "This address is not allowed to call this API.")
    if body.status.strip().lower() != "completed":
        raise refuse(422, "invalid_status", 'status must be "Completed".')
    try:
        result, b = booking_service.complete_from_spark(db, body.booking_id, body.comments)
        cfg.key_last_used_at = now_utc()
        commit(db)
    except ServiceError as e:
        db.rollback()
        raise refuse(e.status_code, e.code, e.message) from None
    _log(result, 200, **info)
    return {"status": result, "booking_id": str(b.id)}


# -------------------------------------------------------------------------------------------------- admin
class SparkConfigIn(BaseModel):
    enabled: bool | None = None
    complete_enabled: bool | None = None
    base_url: str | None = Field(default=None, max_length=300)   # '' clears it
    allowed_ips: list[str] | None = Field(default=None, max_length=50)
    allowed_hosts: list[str] | None = Field(default=None, max_length=20)


def _config_out(db: Session) -> dict:
    cfg = _cfg(db)
    base = (cfg.base_url or settings_service.get_setting(db, "public_base_url") or get_settings().app_base_url).rstrip("/")
    rows = db.scalars(select(AuditLog).where(AuditLog.action == "spark.call").order_by(AuditLog.created_at.desc()).limit(15)).all()
    return {
        "enabled": cfg.enabled, "complete_enabled": bool(cfg.complete_enabled), "has_key": bool(cfg.key_hash), "key_prefix": cfg.key_prefix,
        "key_created_at": cfg.key_created_at, "key_last_used_at": cfg.key_last_used_at,
        "allowed_ips": list(cfg.allowed_ips or []), "allowed_hosts": list(cfg.allowed_hosts or []),
        "endpoint": f"{base}/api/integrations/spark/reports", "status_endpoint": f"{base}/api/integrations/spark/bookings/status", "base_url": cfg.base_url,
        "recent_calls": [{"at": r.created_at, **(r.new_value or {})} for r in rows],
    }


@admin.get("")
def get_config(db: Session = Depends(get_db)) -> dict:
    out = _config_out(db)
    commit(db)
    return out


@admin.put("")
def update_config(body: SparkConfigIn, admin_user: User = Depends(require_admin), db: Session = Depends(get_db)) -> dict:
    cfg = _cfg(db)
    prev = {"enabled": cfg.enabled, "complete_enabled": bool(cfg.complete_enabled), "base_url": cfg.base_url, "allowed_ips": list(cfg.allowed_ips or []), "allowed_hosts": list(cfg.allowed_hosts or [])}
    if body.base_url is not None:
        u = body.base_url.strip().rstrip("/")
        if u and (not u.startswith(("http://", "https://")) or " " in u or "\n" in u):
            raise bad_request("The address must start with http:// or https:// (for example http://hackeduler.internal:8080).")
        cfg.base_url = u or None
    if body.allowed_ips is not None:
        ips = [i.strip() for i in body.allowed_ips if i.strip()]
        for i in ips:
            try:
                ipaddress.ip_network(i, strict=False)
            except ValueError:
                raise bad_request(f"'{i}' is not a valid IP address or range (for example 10.20.0.15 or 10.20.0.0/24).") from None
        cfg.allowed_ips = ips
    if body.allowed_hosts is not None:
        hosts = [h.strip().lower().lstrip("*.") for h in body.allowed_hosts if h.strip()]
        if any(" " in h or "/" in h or ":" in h for h in hosts):
            raise bad_request("Allowed addresses must be host names such as sharepoint.com.")
        cfg.allowed_hosts = hosts
    if body.enabled is not None:
        if body.enabled and not cfg.key_hash:
            raise bad_request("Generate an API key before switching the feed on.", "no_api_key")
        cfg.enabled = body.enabled
    if body.complete_enabled is not None:
        if body.complete_enabled and not cfg.key_hash:
            raise bad_request("Generate an API key before switching this on.", "no_api_key")
        cfg.complete_enabled = body.complete_enabled
    audit.record(db, "integration.spark_updated", admin_user, entity_type="integration", entity_id="spark", previous=prev,
                 new={"enabled": cfg.enabled, "complete_enabled": bool(cfg.complete_enabled), "base_url": cfg.base_url, "allowed_ips": list(cfg.allowed_ips or []), "allowed_hosts": list(cfg.allowed_hosts or [])})
    commit(db)
    return _config_out(db)


@admin.post("/key")
def new_key(admin_user: User = Depends(require_admin), db: Session = Depends(get_db)) -> dict:
    """Generate (or replace) the API key. The plain key is in this response only; the old key stops working at once."""
    cfg = _cfg(db)
    key = KEY_PREFIX + secrets.token_urlsafe(32)
    cfg.key_hash, cfg.key_prefix, cfg.key_created_at, cfg.key_last_used_at = _hash(key), key[:len(KEY_PREFIX) + 4], now_utc(), None
    audit.record(db, "integration.spark_key_generated", admin_user, entity_type="integration", entity_id="spark", new={"key_prefix": cfg.key_prefix})
    commit(db)
    return {**_config_out(db), "api_key": key}
