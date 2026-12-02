"""The admin decides 'suitable to scan' (Yes / No) when approving; a manual allocation sets it directly;
it can be changed later, filtered, exported and audited. It is internal: requesters and engineers never see it and no email is sent."""
import uuid

import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.models import AuditLog, Booking, EmailNotificationLog

from .conftest import MON, booking_payload


def _pending(req1, data, offset=0):
    from datetime import timedelta
    r = req1.post("/api/bookings", json=booking_payload(data, start=MON + timedelta(weeks=offset)))
    assert r.status_code == 201, r.text
    return r.json()


def _audit(bid, action):
    db = SessionLocal()
    rows = list(db.scalars(select(AuditLog).where(AuditLog.booking_id == uuid.UUID(bid), AuditLog.action == action)))
    db.close()
    return rows


def test_a_new_request_is_not_decided(req1, admin, data):
    b = _pending(req1, data)
    assert admin.get(f"/api/admin/bookings/{b['id']}").json()["booking"]["suitable_to_scan"] is None


@pytest.mark.parametrize("answer", [True, False])
def test_approving_records_the_decision(req1, admin, data, answer):
    b = _pending(req1, data)
    r = admin.post(f"/api/admin/bookings/{b['id']}/approve", json={"suitable_to_scan": answer})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "approved" and r.json()["suitable_to_scan"] is answer
    approved = _audit(b["id"], "booking.approved")[0]
    assert approved.new_value["suitable_to_scan"] is answer and approved.previous_value["suitable_to_scan"] is None


def test_approving_needs_the_decision(req1, admin, data):
    b = _pending(req1, data)
    for body in (None, {}, {"suitable_to_scan": None}):
        r = admin.post(f"/api/admin/bookings/{b['id']}/approve", **({"json": body} if body is not None else {}))
        assert r.status_code == 422 and r.json()["error"]["code"] == "scan_decision_required", r.text
    assert admin.get(f"/api/admin/bookings/{b['id']}").json()["booking"]["status"] == "pending_approval"   # nothing was approved
    assert admin.post(f"/api/admin/bookings/{b['id']}/approve", json={"suitable_to_scan": "maybe"}).status_code == 422


def test_manual_allocation_sets_it_directly(admin, data):
    assert admin.post("/api/admin/bookings", json=booking_payload(data, suitable_to_scan=True)).json()["suitable_to_scan"] is True
    from datetime import timedelta
    b = admin.post("/api/admin/bookings", json=booking_payload(data, start=MON + timedelta(weeks=3))).json()
    assert b["status"] == "approved" and b["suitable_to_scan"] is False       # untouched box = No: the admin did decide


def test_requesters_cannot_set_it(req1, data):
    r = req1.post("/api/bookings", json=booking_payload(data, suitable_to_scan=True))
    assert r.status_code == 422                                                # unknown field is refused
    b = _pending(req1, data, offset=2)
    assert "suitable_to_scan" not in req1.get(f"/api/bookings/{b['id']}").json()


def test_admin_can_change_it_later_with_audit_and_no_email(admin, data):
    b = admin.post("/api/admin/bookings", json=booking_payload(data, suitable_to_scan=True)).json()
    r = admin.patch(f"/api/admin/bookings/{b['id']}", json={"reason": "scanner now supports it", "suitable_to_scan": False})
    assert r.status_code == 200 and r.json()["suitable_to_scan"] is False
    ev = _audit(b["id"], "booking.scan_changed")
    assert len(ev) == 1 and ev[0].previous_value == {"suitable_to_scan": True} and ev[0].new_value == {"suitable_to_scan": False}
    db = SessionLocal()
    mails = [m for m in db.scalars(select(EmailNotificationLog).where(EmailNotificationLog.booking_id == uuid.UUID(b["id"])))
             if m.template_key == "booking_modified_poc"]
    db.close()
    assert mails == []                                                          # internal flag: the POC is not emailed
    same = admin.patch(f"/api/admin/bookings/{b['id']}", json={"reason": "again", "suitable_to_scan": False})
    assert same.status_code == 422                                              # no change supplied


def test_it_can_be_set_on_a_booking_in_any_status(req1, admin, data):
    b = _pending(req1, data)
    assert admin.post(f"/api/admin/bookings/{b['id']}/reject", json={"reason": "no"}).status_code == 200
    r = admin.patch(f"/api/admin/bookings/{b['id']}", json={"reason": "classify", "suitable_to_scan": True})
    assert r.status_code == 200 and r.json()["status"] == "rejected" and r.json()["suitable_to_scan"] is True


def test_engineers_cannot_change_it(admin, data):
    from .conftest import PASSWORD, Api
    b = admin.post("/api/admin/bookings", json=booking_payload(data)).json()
    admin.post("/api/admin/users", json={"email": "eng9@test.local", "full_name": "Eng Nine", "password": PASSWORD,
                                         "role": "resource", "resource_id": str(data["resources"][0].id)})
    eng = Api("eng9@test.local")
    r = eng.patch(f"/api/resource/bookings/{b['id']}", json={"reason": "x", "suitable_to_scan": True})
    assert r.status_code in (403, 422)
    db = SessionLocal()
    assert db.get(Booking, uuid.UUID(b["id"])).suitable_to_scan is False
    db.close()


def test_list_filter_and_export(req1, admin, data):
    from datetime import timedelta
    yes = admin.post("/api/admin/bookings", json=booking_payload(data, suitable_to_scan=True)).json()
    no = admin.post("/api/admin/bookings", json=booking_payload(data, start=MON + timedelta(weeks=3))).json()
    undecided = _pending(req1, data, offset=6)
    ids = lambda q: {x["id"] for x in admin.get(f"/api/admin/bookings?{q}").json()["items"]}
    assert ids("scan=yes") == {yes["id"]}
    assert ids("scan=no") == {no["id"]}
    assert ids("scan=none") == {undecided["id"]}
    assert ids("") == {yes["id"], no["id"], undecided["id"]}
    assert admin.get("/api/admin/bookings?scan=maybe").status_code == 422
    sorted_ = [x["id"] for x in admin.get("/api/admin/bookings?sort_by=scan&sort_dir=desc").json()["items"]]
    assert sorted_[0] in {yes["id"], undecided["id"]} and len(sorted_) == 3
    csv = admin.get("/api/admin/reports/bookings.csv?scan=yes").text.splitlines()
    assert csv[0].count("Suitable to Scan") == 1 and len(csv) == 2 and yes["id"] in csv[1]
    col = csv[0].split(",").index("Suitable to Scan")
    assert csv[1].split(",")[col] == "Yes"


def test_existing_bookings_keep_no_decision(req1, admin, data):
    """Migration 0027 adds a nullable column: whatever existed before stays 'not decided'."""
    b = _pending(req1, data)
    db = SessionLocal()
    assert db.get(Booking, uuid.UUID(b["id"])).suitable_to_scan is None
    db.close()
