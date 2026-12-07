"""Admin 'dismiss' from the pending-action lists: hidden for admin and engineer, booking itself untouched."""
import uuid
from datetime import date, timedelta

from app.db import SessionLocal
from app.models import Booking
from app.services import booking_service

from .conftest import MON, booking_payload


def _overdue(req1, admin, data):
    b = req1.post("/api/bookings", json=booking_payload(data, start=MON)).json()
    admin.post(f"/api/admin/bookings/{b['id']}/approve", json={"suitable_to_scan": True})
    db = SessionLocal()
    x = db.get(Booking, uuid.UUID(b["id"]))
    x.start_date, x.end_date = date.today() - timedelta(days=10), date.today() - timedelta(days=3)
    rid = x.resource_id
    db.commit()
    db.close()
    return b["id"], rid


def _engineer_list(rid):
    db = SessionLocal()
    try:
        return [str(b.id) for b in booking_service.pending_completion(db, rid)]
    finally:
        db.close()


def test_dismiss_hides_it_from_admin_and_engineer_but_not_the_booking(req1, admin, data):
    bid, rid = _overdue(req1, admin, data)
    assert admin.get("/api/admin/pending-actions").json()["counts"]["total"] == 1 and bid in _engineer_list(rid)
    r = admin.post(f"/api/admin/bookings/{bid}/dismiss-pending", json={"note": "Test booking"})
    assert r.status_code == 200 and r.json()["pending_dismissed_at"] and r.json()["pending_dismissed_reason"] == "Test booking"
    assert r.json()["pending_dismissed_by_name"] and r.json()["status"] == "approved"
    assert admin.get("/api/admin/pending-actions").json()["counts"]["total"] == 0 and bid not in _engineer_list(rid)
    # the booking is untouched and still visible everywhere else
    assert req1.get(f"/api/bookings/{bid}").status_code == 200
    assert bid in [x["id"] for x in admin.get("/api/admin/bookings").json()["items"]]


def test_dismissed_report_item_stays_hidden_after_completion(req1, admin, data):
    bid, _ = _overdue(req1, admin, data)
    admin.post(f"/api/admin/bookings/{bid}/dismiss-pending", json={})
    assert admin.post(f"/api/admin/bookings/{bid}/complete", json={}).status_code == 200
    assert admin.get("/api/admin/pending-actions").json()["counts"]["total"] == 0


def test_show_again_and_idempotent(req1, admin, data):
    bid, rid = _overdue(req1, admin, data)
    admin.post(f"/api/admin/bookings/{bid}/dismiss-pending", json={})
    assert admin.post(f"/api/admin/bookings/{bid}/dismiss-pending", json={}).status_code == 200
    r = admin.post(f"/api/admin/bookings/{bid}/undismiss-pending")
    assert r.status_code == 200 and r.json()["pending_dismissed_at"] is None
    assert admin.get("/api/admin/pending-actions").json()["counts"]["total"] == 1 and bid in _engineer_list(rid)


def test_admin_only(req1, req2, admin, data):
    bid, _ = _overdue(req1, admin, data)
    for who in (req1, req2):
        assert who.post(f"/api/admin/bookings/{bid}/dismiss-pending", json={}).status_code == 403
        assert who.post(f"/api/admin/bookings/{bid}/undismiss-pending").status_code == 403
