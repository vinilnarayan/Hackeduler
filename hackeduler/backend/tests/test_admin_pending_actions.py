"""Admin 'pending actions' popup: per engineer, bookings to mark complete and reports to share."""
from datetime import date, timedelta

from app.db import SessionLocal
from app.models import Booking, BookingStatus

from .conftest import MON, booking_payload
import uuid


def _approved(req1, admin, data):
    b = req1.post("/api/bookings", json=booking_payload(data, start=MON)).json()
    assert admin.post(f"/api/admin/bookings/{b['id']}/approve", json={"suitable_to_scan": True}).status_code == 200
    return b["id"]


def _set(bid, **kw):
    db = SessionLocal()
    b = db.get(Booking, uuid.UUID(bid))
    for k, v in kw.items():
        setattr(b, k, v)
    db.commit(); db.close()


def test_nothing_pending_when_not_overdue(req1, admin, data):
    _approved(req1, admin, data)
    r = admin.get("/api/admin/pending-actions")
    assert r.status_code == 200 and r.json()["counts"]["total"] == 0


def test_overdue_booking_needs_completion_then_report(req1, admin, data):
    bid = _approved(req1, admin, data)
    _set(bid, start_date=date.today() - timedelta(days=10), end_date=date.today() - timedelta(days=3))
    j = admin.get("/api/admin/pending-actions").json()
    assert j["counts"]["complete"] == 1 and j["counts"]["report"] == 0
    item = j["engineers"][0]["items"][0]
    assert item["kind"] == "complete" and item["booking_id"] == bid and item["days_since_end"] >= 3 and item["activity_name"]
    _set(bid, status=BookingStatus.COMPLETED)
    j = admin.get("/api/admin/pending-actions").json()
    assert j["counts"]["complete"] == 0 and j["counts"]["report"] == 1
    _set(bid, report_shared=True, report_type="Met")
    assert admin.get("/api/admin/pending-actions").json()["counts"]["total"] == 0


def test_admin_only(req1):
    assert req1.get("/api/admin/pending-actions").status_code == 403
