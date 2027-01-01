"""Emails to the admins: ONE message addressed To all admin notification recipients (not one email per admin)."""
from sqlalchemy import select

from app.db import SessionLocal
import uuid
from app.models import AuditLog, EmailNotificationLog
from app.services import email_sender

from .conftest import MON, booking_payload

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


def test_admin_sends_a_message_to_the_pocs_of_selected_bookings(admin, data):
    admin.put("/api/admin/settings", json={"values": {"admin_notification_recipients": ["boss1@example.com", "boss2@example.com"]}})
    one = admin.post("/api/admin/bookings", json=booking_payload(data, 0, start=MON, application_name="App One", poc_name="Pat One", poc_email="pat@example.com")).json()
    two = admin.post("/api/admin/bookings", json=booking_payload(data, 1, start=MON, application_name="App Two", poc_name="Pat One", poc_email="pat@example.com")).json()   # same POC
    payload = {"booking_ids": [one["id"], two["id"]], "subject": "Need credentials for {{Application Name}}",
               "message": "Hello again,\nPlease share them for {{Application Name}} ({{Booking ID}}).", "importance": "high"}
    r = admin.post("/api/admin/bookings/send-email", json=payload)
    assert r.status_code == 200 and r.json() == {"queued": 2, "skipped": []}                  # one email per booking, even for the same POC
    db = SessionLocal()
    try:
        rows = db.scalars(select(EmailNotificationLog).where(EmailNotificationLog.template_key == "admin_message_poc").order_by(EmailNotificationLog.subject)).all()
        assert [x.subject for x in rows] == ["[Hackeduler] Need credentials for App One", "[Hackeduler] Need credentials for App Two"]
        for x, b in zip(rows, (one, two)):
            assert x.recipient == "pat@example.com" and x.cc == "boss1@example.com, boss2@example.com" and x.importance == "high" and x.booking_id == uuid.UUID(b["id"])
            assert "Importance: High" in x.body and f"({b['id']})" in x.body and "Hello Pat One," in x.body
            assert "Importance: High" in x.body_html and "<!doctype" in x.body_html.lower() and "Offensive Security Team" in x.body
            m = email_sender.build_message(db, x)
            assert m["X-Priority"].startswith("1") and m["Importance"] == "High" and m["Cc"].startswith("boss1@example.com")
        assert db.scalars(select(AuditLog).where(AuditLog.action == "booking.admin_email")).all().__len__() == 2
    finally:
        db.close()
    # low: no banner, no priority header; medium: banner only
    admin.post("/api/admin/bookings/send-email", json={**payload, "booking_ids": [one["id"]], "subject": "Low one", "importance": "low"})
    admin.post("/api/admin/bookings/send-email", json={**payload, "booking_ids": [one["id"]], "subject": "Medium one", "importance": "medium"})
    db = SessionLocal()
    try:
        low = db.scalars(select(EmailNotificationLog).where(EmailNotificationLog.subject == "[Hackeduler] Low one")).one()
        med = db.scalars(select(EmailNotificationLog).where(EmailNotificationLog.subject == "[Hackeduler] Medium one")).one()
        assert "Importance" not in low.body and email_sender.build_message(db, low)["Importance"] is None
        assert "Importance: Medium" in med.body and email_sender.build_message(db, med)["Importance"] == "Normal"
    finally:
        db.close()


def test_admin_send_email_validation(admin, req1, data):
    b = admin.post("/api/admin/bookings", json=booking_payload(data, 0, start=MON)).json()
    url = "/api/admin/bookings/send-email"
    ok = {"booking_ids": [b["id"]], "subject": "Hi", "message": "Body"}
    assert admin.post(url, json={**ok, "subject": "  "}).status_code == 422
    assert admin.post(url, json={**ok, "message": ""}).status_code == 422
    assert admin.post(url, json={**ok, "importance": "urgent"}).status_code == 422
    assert admin.post(url, json={**ok, "booking_ids": []}).status_code == 422
    assert admin.post(url, json={**ok, "booking_ids": [b["id"]] * 2 + [str(uuid.uuid4())]}).status_code == 404
    assert admin.post(url, json={**ok, "message": "Hello {{Not A Variable}}"}).status_code == 422
    assert admin.post(url, json={**ok, "subject": "<b>x</b>"}).status_code == 422               # no markup, as everywhere
    assert req1.post(url, json=ok).status_code == 403                                           # admin only
