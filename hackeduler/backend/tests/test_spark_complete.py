"""Spark 'Ready for Review' -> the booking becomes Completed (own switch, same key), then the report call follows."""
import uuid
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db import SessionLocal
from app.main import app
from app.models import AuditLog, Booking, BookingStatusHistory, EmailNotificationLog

from .conftest import MON, booking_payload

URL = "/api/integrations/spark/bookings/status"


@pytest.fixture()
def client(data):
    return TestClient(app)


@pytest.fixture()
def key(admin):
    k = admin.post("/api/admin/integrations/spark/key").json()["api_key"]
    assert admin.put("/api/admin/integrations/spark", json={"complete_enabled": True}).status_code == 200
    return k


def _approved(req1, admin, data):
    b = req1.post("/api/bookings", json=booking_payload(data, start=MON)).json()
    assert admin.post(f"/api/admin/bookings/{b['id']}/approve", json={"suitable_to_scan": True}).status_code == 200
    return b["id"]


def _call(client, key, bid, status="Completed", **extra):
    return client.post(URL, headers={"X-API-Key": key} if key else {}, json={"booking_id": bid, "status": status, **extra})


def _status(bid):
    db = SessionLocal()
    try:
        return db.get(Booking, uuid.UUID(bid)).status
    finally:
        db.close()


def test_off_by_default_and_needs_a_key(client, admin, req1, data):
    assert admin.put("/api/admin/integrations/spark", json={"complete_enabled": True}).status_code == 422
    bid = _approved(req1, admin, data)
    k = admin.post("/api/admin/integrations/spark/key").json()["api_key"]
    r = _call(client, k, bid)
    assert r.status_code == 403 and r.json()["error"]["code"] == "integration_disabled" and _status(bid) == "approved"


def test_completes_an_approved_booking_before_its_end_date_without_email(client, admin, req1, data, key):
    bid = _approved(req1, admin, data)
    db = SessionLocal()
    mails = db.scalar(select(func.count()).select_from(EmailNotificationLog))
    db.close()
    r = _call(client, key, bid, comments="Ready for Review in Spark")
    assert r.status_code == 200 and r.json() == {"status": "completed", "booking_id": bid}
    assert _status(bid) == "completed"
    db = SessionLocal()
    try:
        h = db.scalars(select(BookingStatusHistory).where(BookingStatusHistory.booking_id == uuid.UUID(bid), BookingStatusHistory.to_status == "completed")).one()
        assert h.to_status == "completed" and h.changed_by is None and "Spark" in h.reason
        assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "booking.completed", AuditLog.booking_id == bid)) == 1
        assert db.scalar(select(func.count()).select_from(EmailNotificationLog)) == mails          # no notification
    finally:
        db.close()
    detail = admin.get(f"/api/admin/bookings/{bid}").json()
    assert detail["status_history"][-1]["changed_by"] == "Spark"


def test_repeat_is_harmless(client, admin, req1, data, key):
    bid = _approved(req1, admin, data)
    assert _call(client, key, bid).status_code == 200
    r = _call(client, key, bid, status="completed")
    assert r.status_code == 200 and r.json()["status"] == "already_completed"


def test_refusals(client, admin, req1, data, key):
    pending = req1.post("/api/bookings", json=booking_payload(data, 1, start=MON)).json()["id"]
    r = _call(client, key, pending)
    assert r.status_code == 409 and r.json()["error"]["code"] == "invalid_state" and _status(pending) == "pending_approval"
    assert _call(client, key, str(uuid.uuid4())).status_code == 404
    bid = _approved(req1, admin, data)
    r = _call(client, key, bid, status="Rejected")
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_status" and _status(bid) == "approved"
    assert _call(client, "hk_spark_wrong", bid).status_code == 401
    assert _call(client, None, bid).status_code == 401


def test_address_list_applies(client, admin, req1, data, key):
    admin.put("/api/admin/integrations/spark", json={"allowed_ips": ["10.9.9.9"]})
    bid = _approved(req1, admin, data)
    r = _call(client, key, bid)
    assert r.status_code == 403 and r.json()["error"]["code"] == "ip_not_allowed"


def test_completed_first_then_report_and_calls_are_logged(client, admin, req1, data, key):
    admin.put("/api/admin/integrations/spark", json={"enabled": True})
    bid = _approved(req1, admin, data)
    assert _call(client, key, bid).status_code == 200
    r = client.post("/api/integrations/spark/reports", headers={"X-API-Key": key},
                    json={"booking_id": bid, "report_name": "Met Report", "report_url": "https://contoso.sharepoint.com/r.pdf"})
    assert r.status_code == 200 and r.json()["status"] == "saved"
    cfg = admin.get("/api/admin/integrations/spark").json()
    assert cfg["complete_enabled"] is True and cfg["status_endpoint"].endswith("/api/integrations/spark/bookings/status")
    assert {c.get("call") for c in cfg["recent_calls"]} >= {"status", None}
    assert any(c["result"] == "completed" for c in cfg["recent_calls"])
