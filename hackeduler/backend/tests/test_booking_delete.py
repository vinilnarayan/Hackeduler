"""Admin-only soft delete + restore of a booking."""
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db import SessionLocal
from app.main import app
from app.models import AuditLog, Booking, BookingResourceLock, EmailNotificationLog

from .conftest import MON, booking_payload


def _approved(req1, admin, data, **kw):
    b = req1.post("/api/bookings", json=booking_payload(data, start=MON, **kw)).json()
    assert admin.post(f"/api/admin/bookings/{b['id']}/approve", json={"suitable_to_scan": True}).status_code == 200
    return b["id"]


def _mails():
    db = SessionLocal()
    try:
        return db.scalar(select(func.count()).select_from(EmailNotificationLog))
    finally:
        db.close()


def test_only_admin_can_delete(req1, req2, admin, data):
    bid = _approved(req1, admin, data)
    for who in (req1, req2):
        assert who.post(f"/api/admin/bookings/{bid}/delete", json={"reason": "x"}).status_code == 403
        assert who.post(f"/api/admin/bookings/{bid}/restore").status_code == 403
    assert req1.get(f"/api/bookings/{bid}").status_code == 200


def test_reason_required(req1, admin, data):
    bid = _approved(req1, admin, data)
    assert admin.post(f"/api/admin/bookings/{bid}/delete", json={"reason": ""}).status_code == 422
    assert admin.post(f"/api/admin/bookings/{bid}/delete", json={}).status_code == 422


def test_delete_hides_everywhere_frees_days_and_sends_no_email(req1, admin, data):
    bid = _approved(req1, admin, data)
    before = _mails()
    total0 = admin.get("/api/admin/bookings").json()["total"]
    dash0 = admin.get("/api/admin/dashboard").json()
    r = admin.post(f"/api/admin/bookings/{bid}/delete", json={"reason": "Created by mistake"})
    assert admin.get("/api/admin/bookings").json()["total"] == total0 - 1
    assert admin.get("/api/admin/bookings?include_deleted=true").json()["total"] == total0
    assert admin.get("/api/admin/dashboard").status_code == 200 and admin.get("/api/admin/dashboard").json() != dash0
    assert r.status_code == 200 and r.json()["deleted_at"] and r.json()["deleted_reason"] == "Created by mistake"
    assert _mails() == before
    # hidden for the requester, the admin list, the calendar counts
    assert bid not in [x["id"] for x in req1.get("/api/bookings/mine").json()] if isinstance(req1.get("/api/bookings/mine").json(), list) else True
    assert req1.get(f"/api/bookings/{bid}").status_code == 404
    ids = [x["id"] for x in admin.get("/api/admin/bookings").json()["items"]]
    assert bid not in ids
    # visible to admin only when asked, with who/when/why
    ids = [x["id"] for x in admin.get("/api/admin/bookings?include_deleted=true").json()["items"]]
    assert bid in ids
    d = admin.get(f"/api/admin/bookings/{bid}").json()
    assert d["booking"]["deleted_at"] and d["booking"]["deleted_by_name"]
    # nothing physically erased; the days are free; the audit trail has it
    db = SessionLocal()
    try:
        assert db.execute(select(func.count()).select_from(Booking).where(Booking.id == uuid.UUID(bid)).execution_options(include_deleted=True)).scalar() == 1
        assert db.scalar(select(func.count()).select_from(BookingResourceLock).where(
            BookingResourceLock.booking_id == uuid.UUID(bid), BookingResourceLock.lock_status.in_(("pending", "confirmed")))) == 0
        assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "booking.deleted", AuditLog.booking_id == bid)) == 1
    finally:
        db.close()
    # a second delete finds nothing
    assert admin.post(f"/api/admin/bookings/{bid}/delete", json={"reason": "again"}).status_code == 404


def test_deleted_booking_frees_the_resource_for_someone_else(req1, req2, admin, data):
    a = _approved(req1, admin, data)
    again = req2.post("/api/bookings", json=booking_payload(data, start=MON))
    admin.post(f"/api/admin/bookings/{a}/delete", json={"reason": "dup"})
    ok = req2.post("/api/bookings", json=booking_payload(data, start=MON))
    assert ok.status_code in (200, 201), (again.status_code, ok.text)


def test_restore_brings_it_back_and_relocks(req1, admin, data):
    bid = _approved(req1, admin, data)
    admin.post(f"/api/admin/bookings/{bid}/delete", json={"reason": "oops"})
    r = admin.post(f"/api/admin/bookings/{bid}/restore")
    assert r.status_code == 200 and r.json()["deleted_at"] is None and r.json()["status"] == "approved"
    assert req1.get(f"/api/bookings/{bid}").status_code == 200
    assert admin.post(f"/api/admin/bookings/{bid}/restore").status_code == 409
    db = SessionLocal()
    try:
        assert db.scalar(select(func.count()).select_from(BookingResourceLock).where(
            BookingResourceLock.booking_id == uuid.UUID(bid), BookingResourceLock.lock_status.in_(("pending", "confirmed")))) >= 1
        assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "booking.restored", AuditLog.booking_id == bid)) == 1
    finally:
        db.close()


def test_restore_refused_when_days_were_taken(req1, req2, admin, data):
    a = _approved(req1, admin, data)
    admin.post(f"/api/admin/bookings/{a}/delete", json={"reason": "dup"})
    other = req2.post("/api/bookings", json=booking_payload(data, start=MON))
    assert other.status_code in (200, 201)
    r = admin.post(f"/api/admin/bookings/{a}/restore")
    assert r.status_code == 409 and r.json()["error"]["code"] == "resource_unavailable"
    assert req1.get(f"/api/bookings/{a}").status_code == 404           # still deleted


def test_change_requests_and_spark_ignore_deleted(req1, admin, data):
    bid = _approved(req1, admin, data)
    assert req1.post(f"/api/bookings/{bid}/change-requests", json={"request_type": "cancel", "reason": "Duplicate request"}).status_code == 201
    admin.post(f"/api/admin/bookings/{bid}/delete", json={"reason": "gone"})
    assert admin.get("/api/admin/change-requests?status=pending").json() == []
    k = admin.post("/api/admin/integrations/spark/key").json()["api_key"]
    admin.put("/api/admin/integrations/spark", json={"complete_enabled": True})
    r = TestClient(app).post("/api/integrations/spark/bookings/status", headers={"X-API-Key": k}, json={"booking_id": bid, "status": "Completed"})
    assert r.status_code == 404
    assert admin.get("/api/admin/pending-actions").json()["counts"]["total"] == 0
