"""My Bookings shows the engineer's name instead of 'Resource NN' once a booking is no longer pending
(approved, completed, cancelled ...). Pending bookings, calendars and other endpoints keep the anonymous name."""
from datetime import timedelta

from .conftest import MON, booking_payload


def _new(req1, data):
    r = req1.post("/api/bookings", json=booking_payload(data, start=MON))
    assert r.status_code == 201, r.text
    return r.json()


def _row(req, bid):
    return next(x for x in req.get("/api/bookings/mine").json() if x["id"] == bid)


def test_pending_stays_anonymous(req1, data):
    b = _new(req1, data)
    assert _row(req1, b["id"])["resource_names"] == []
    assert "Secret Engineer" not in req1.get(f"/api/bookings/{b['id']}").text


def test_approved_shows_engineer_name(req1, admin, data):
    b = _new(req1, data)
    assert admin.post(f"/api/admin/bookings/{b['id']}/approve", json={"suitable_to_scan": True}).status_code == 200
    row = _row(req1, b["id"])
    assert row["resource_names"] and all("Secret Engineer" in n for n in row["resource_names"])
    assert "@offsec.local" not in req1.get("/api/bookings/mine").text


def test_cancelled_keeps_the_name(req1, admin, data):
    b = _new(req1, data)
    admin.post(f"/api/admin/bookings/{b['id']}/approve", json={"suitable_to_scan": True})
    assert admin.post(f"/api/admin/bookings/{b['id']}/cancel", json={"reason": "No longer required"}).status_code == 200
    row = _row(req1, b["id"])
    assert row["status"] == "cancelled" and row["resource_names"] and row["start_date"]


def test_calendar_and_resources_still_anonymous(req1, admin, data):
    b = _new(req1, data)
    admin.post(f"/api/admin/bookings/{b['id']}/approve", json={"suitable_to_scan": True})
    assert "Secret Engineer" not in req1.get("/api/resources").text
