"""Emails to the admins: ONE message addressed To all admin notification recipients (not one email per admin)."""
from sqlalchemy import select

from app.db import SessionLocal
from app.models import EmailNotificationLog
from app.services import email_sender

from .conftest import booking_payload

ADMINS = ["admin1@example.com", "admin2@example.com", "Admin3@example.com", "admin1@example.com"]   # one duplicate


def _rows(key, booking_id):
    db = SessionLocal()
    try:
        rows = db.scalars(select(EmailNotificationLog).where(EmailNotificationLog.template_key == key,
                                                             EmailNotificationLog.booking_id == booking_id)).all()
        return [(r.recipient, email_sender.build_message(db, r)["To"]) for r in rows]
    finally:
        db.close()


def test_new_request_goes_to_all_admins_in_one_email(req1, admin, data):
    assert admin.put("/api/admin/settings", json={"values": {"admin_notification_recipients": ADMINS}}).status_code == 200
    b = req1.post("/api/bookings", json=booking_payload(data)).json()
    rows = _rows("booking_submitted_admin", b["id"])
    assert len(rows) == 1                                                         # one email, not one per admin
    recipient, to_header = rows[0]
    assert recipient == "admin1@example.com, admin2@example.com, Admin3@example.com"   # de-duplicated, everyone visible
    assert to_header == recipient


def test_change_request_goes_to_all_admins_in_one_email(req1, admin, data):
    admin.put("/api/admin/settings", json={"values": {"admin_notification_recipients": ADMINS[:3]}})
    b = req1.post("/api/bookings", json=booking_payload(data)).json()
    admin.post(f"/api/admin/bookings/{b['id']}/approve", json={"suitable_to_scan": True})
    assert req1.post(f"/api/bookings/{b['id']}/change-requests", json={"request_type": "cancel", "reason": "Release delayed"}).status_code == 201
    rows = _rows("change_request_admin", b["id"])
    assert len(rows) == 1 and rows[0][0].count("@") == 3


def test_single_admin(req1, admin, data):
    admin.put("/api/admin/settings", json={"values": {"admin_notification_recipients": ["only@example.com"]}})
    b = req1.post("/api/bookings", json=booking_payload(data)).json()
    assert [r[0] for r in _rows("booking_submitted_admin", b["id"])] == ["only@example.com"]


def test_no_admins_configured_sends_nothing_and_does_not_fail(req1, admin, data):
    admin.put("/api/admin/settings", json={"values": {"admin_notification_recipients": []}})
    r = req1.post("/api/bookings", json=booking_payload(data))
    assert r.status_code == 201, r.text
    assert _rows("booking_submitted_admin", r.json()["id"]) == []


def test_change_request_email_names_the_person_who_asked(req1, req2, admin, data):
    """A POC cancelling someone else's booking: the admin email says who asked, not the booking's owner."""
    import uuid
    from app.models import Booking
    b = req1.post("/api/bookings", json=booking_payload(data)).json()
    admin.post(f"/api/admin/bookings/{b['id']}/approve", json={"suitable_to_scan": True})
    db = SessionLocal()
    db.get(Booking, uuid.UUID(b["id"])).poc_email = "req2@test.local"
    db.commit()
    db.close()
    assert req2.post(f"/api/bookings/{b['id']}/change-requests", json={"request_type": "cancel", "reason": "Duplicate request"}).status_code == 201
    db = SessionLocal()
    try:
        row = db.scalars(select(EmailNotificationLog).where(EmailNotificationLog.template_key == "change_request_admin",
                                                            EmailNotificationLog.booking_id == b["id"])).one()
        requester_line = [ln for ln in row.body.splitlines() if "Requester:" in ln][0]
    finally:
        db.close()
    def nm(c):
        j = c.get("/api/auth/me").json()
        return (j.get("user") or j)["full_name"]
    name2, name1 = nm(req2), nm(req1)
    assert name2 in requester_line and name1 not in requester_line
    crs = admin.get("/api/admin/change-requests?status=pending").json()
    assert crs[0]["requested_by_name"] == name2


def test_admin_modify_can_skip_the_email_and_records_the_choice(admin, req1, data):
    """notify=false: the change is saved and audited, nobody is emailed; notify omitted/true: the usual email."""
    from datetime import timedelta
    from app.services import email_sender
    from .conftest import MON, booking_payload
    from app.db import SessionLocal
    from app.models import AuditLog
    r = admin.post("/api/admin/bookings", json=booking_payload(data, application_name="Quiet App"))
    assert r.status_code == 201, r.text
    bid = r.json()["id"]
    email_sender.SENT_MESSAGES.clear()
    quiet = admin.patch(f"/api/admin/bookings/{bid}", json={"poc_name": "New POC", "reason": "typo", "notify": False})
    assert quiet.status_code == 200 and quiet.json()["poc_name"] == "New POC"
    assert not email_sender.SENT_MESSAGES
    loud = admin.patch(f"/api/admin/bookings/{bid}", json={"poc_name": "Louder POC", "reason": "again"})
    assert loud.status_code == 200 and loud.json()["poc_name"] == "Louder POC"
    db = SessionLocal()
    try:
        actions = [a.action for a in db.query(AuditLog).filter(AuditLog.booking_id == bid).order_by(AuditLog.created_at).all()]
        assert actions.count("booking.modified") == 2 and actions.count("booking.modified_no_email") == 1 and actions.count("booking.modified_email") == 1
    finally:
        db.close()
    assert admin.patch(f"/api/admin/bookings/{bid}", json={"poc_name": "X", "reason": "r", "notify": "maybe"}).status_code == 422
