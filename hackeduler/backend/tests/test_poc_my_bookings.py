"""'My bookings' = bookings I made + bookings that name my login email in the POC list. A POC may also
request cancel / reschedule. Someone who is neither requester nor POC still gets 404."""
import uuid
from datetime import timedelta

from app.db import SessionLocal
from app.models import Booking

from .conftest import MON, booking_payload


def _make(req1, data, poc="Req2@Test.local, other@example.com", offset=0):
    # the API refuses ".local" addresses, but the test users have them, so set the POC list directly
    r = req1.post("/api/bookings", json=booking_payload(data, start=MON + timedelta(weeks=offset)))
    assert r.status_code == 201, r.text
    db = SessionLocal()
    db.get(Booking, uuid.UUID(r.json()["id"])).poc_email = poc
    db.commit(); db.close()
    return r.json()


def test_poc_sees_it_under_my_bookings_case_insensitive(req1, req2, data):
    b = _make(req1, data)
    rows = req2.get("/api/bookings/mine?scope=mine").json()
    row = next(x for x in rows if x["id"] == b["id"])
    assert row["is_poc"] is True and row["is_mine"] is False and row["requester_name"] == "Req One"
    # the requester sees it once, as the requester
    mine = req1.get("/api/bookings/mine?scope=mine").json()
    assert [x["is_mine"] for x in mine if x["id"] == b["id"]] == [True]


def test_requester_who_is_also_poc_appears_once(req1, data):
    b = _make(req1, data, poc="req1@test.local")
    rows = [x for x in req1.get("/api/bookings/mine?scope=mine").json() if x["id"] == b["id"]]
    assert len(rows) == 1 and rows[0]["is_mine"] is True and rows[0]["is_poc"] is False


def test_unrelated_user_does_not_get_it(req1, req2, data):
    b = _make(req1, data, poc="someone@else.com")
    assert all(x["id"] != b["id"] for x in req2.get("/api/bookings/mine?scope=mine").json())
    assert req2.get(f"/api/bookings/{b['id']}").status_code == 404
    assert req2.post(f"/api/bookings/{b['id']}/change-requests", json={"request_type": "cancel", "reason": "x y z please"}).status_code == 404


def test_poc_can_open_and_request_changes(req1, req2, data):
    b = _make(req1, data)
    assert req2.get(f"/api/bookings/{b['id']}").status_code == 200
    assert req2.get(f"/api/bookings/{b['id']}/history").status_code == 200
    r = req2.post(f"/api/bookings/{b['id']}/change-requests", json={"request_type": "cancel", "reason": "No longer needed by the team"})
    assert r.status_code in (200, 201), r.text


def test_poc_can_cancel_pending_when_direct_cancel_is_on(req1, req2, admin, data):
    admin.put("/api/admin/settings", json={"requester_direct_cancel_pending": True})
    b = _make(req1, data)
    r = req2.post(f"/api/bookings/{b['id']}/cancel", json={"reason": "Cancelled by the POC"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "cancelled"


def test_poc_cannot_edit_details(req1, req2, data):
    b = _make(req1, data)
    assert req2.patch(f"/api/bookings/{b['id']}", json={"application_name": "Hacked", "reason": "nope nope"}).status_code in (404, 405, 403)
