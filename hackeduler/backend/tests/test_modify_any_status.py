"""An administrator can edit a booking in any status: completed bookings fully, rejected/cancelled/expired ones their details."""
import uuid

import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.models import Booking, BookingResourceLock, EmailNotificationLog

from .conftest import MON, booking_payload


def _make(admin, data, status):
    b = admin.post("/api/admin/bookings", json=booking_payload(data, start=MON)).json()
    db = SessionLocal()
    bk = db.get(Booking, uuid.UUID(b["id"]))
    bk.status = status
    db.commit()
    db.close()
    return b


def _past(bid):
    """Make a booking's window long gone, as for a real completed booking."""
    from datetime import date
    db = SessionLocal()
    bk = db.get(Booking, uuid.UUID(bid))
    bk.start_date, bk.end_date = date(2020, 1, 6), date(2020, 1, 10)
    db.commit()
    db.close()


def _patch(admin, bid, **body):
    return admin.patch(f"/api/admin/bookings/{bid}", json={"reason": "correction", **body})


def _mails(bid):
    db = SessionLocal()
    rows = list(db.scalars(select(EmailNotificationLog).where(EmailNotificationLog.booking_id == uuid.UUID(bid))))
    db.close()
    return rows


def test_completed_booking_details_can_be_edited_and_the_poc_is_emailed(admin, data):
    b = _make(admin, data, "completed")
    _past(b["id"])
    r = _patch(admin, b["id"], application_name="Renamed App", poc_name="New Poc")
    assert r.status_code == 200, r.text
    assert r.json()["application_name"] == "Renamed App" and r.json()["status"] == "completed"   # window is over: stays completed
    sent = [m for m in _mails(b["id"]) if m.template_key == "booking_modified_poc"]
    assert len(sent) == 1 and "Renamed App" in sent[0].body        # a correction is emailed like any other edit


def test_completed_booking_resources_can_be_changed(admin, data):
    b = _make(admin, data, "completed")                            # dates still in the future => live again, so approved
    r = _patch(admin, b["id"], additional_resources=[{"resource_id": str(data["resources"][1].id)}])
    assert r.status_code == 200, r.text
    assert [x["id"] for x in r.json()["extra_resources"]] == [str(data["resources"][1].id)]
    db = SessionLocal()
    locks = db.scalars(select(BookingResourceLock).where(BookingResourceLock.booking_id == uuid.UUID(b["id"]),
                                                         BookingResourceLock.lock_status.in_(("pending", "confirmed")))).all()
    db.close()
    assert locks and {l.lock_status for l in locks} == {"confirmed"}


@pytest.mark.parametrize("status", ["rejected", "cancelled", "expired"])
def test_inactive_booking_details_editable_schedule_is_not(admin, data, status):
    b = _make(admin, data, status)
    r = _patch(admin, b["id"], application_version="9.9", poc_email="fixed@poc.example")
    assert r.status_code == 200, r.text
    assert r.json()["application_version"] == "9.9" and r.json()["status"] == status
    sent = [m for m in _mails(b["id"]) if m.template_key == "booking_modified_poc"]
    assert len(sent) == 2 and "9.9" in sent[0].body and "Your security assessment booking has been updated by" in sent[0].body
    r = _patch(admin, b["id"], start_date="2027-03-22")
    assert r.status_code == 409
    assert _patch(admin, b["id"], additional_resources=[{"resource_id": str(data["resources"][1].id)}]).status_code == 409


def test_engineer_still_limited_to_approved(admin, data):
    from .conftest import PASSWORD, Api
    b = _make(admin, data, "completed")
    admin.post("/api/admin/users", json={"email": "eng1@test.local", "full_name": "Eng One", "password": PASSWORD,
                                         "role": "resource", "resource_id": str(data["resources"][0].id)})
    r = Api("eng1@test.local").patch(f"/api/resource/bookings/{b['id']}", json={"poc_name": "X", "reason": "r"})
    assert r.status_code in (404, 409)


def test_completed_booking_moved_to_a_future_date_is_reopened_and_can_send_initiation(admin, data):
    from datetime import date, timedelta
    b = _make(admin, data, "completed")
    far = (date.today() + timedelta(days=60))
    far += timedelta(days=(7 - far.weekday()) % 7)                    # a Monday
    _past(b["id"])
    assert admin.get(f"/api/admin/bookings/{b['id']}").json()["booking"]["initiation_email"]["can_send"] is False
    r = _patch(admin, b["id"], start_date=far.isoformat())
    assert r.status_code == 200, r.text
    out = admin.get(f"/api/admin/bookings/{b['id']}").json()
    assert out["booking"]["status"] == "approved" and out["booking"]["initiation_email"]["can_send"] is True
    assert any(h["to_status"] == "approved" for h in out["status_history"])
    assert admin.post(f"/api/admin/bookings/{b['id']}/send-initiation-email", json={}).status_code == 200


def test_saving_a_completed_booking_with_a_future_date_and_no_other_change_reopens_it(admin, data):
    from datetime import date, timedelta
    b = _make(admin, data, "completed")
    far = date.today() + timedelta(days=60)
    far += timedelta(days=(7 - far.weekday()) % 7)
    db = SessionLocal()
    bk = db.get(Booking, uuid.UUID(b["id"]))
    bk.start_date, bk.end_date = far, far + timedelta(days=4)
    db.commit()
    db.close()
    assert _patch(admin, b["id"]).status_code == 200                  # just a reason: reopens, no "no changes" error
    assert admin.get(f"/api/admin/bookings/{b['id']}").json()["booking"]["status"] == "approved"
    # an old completed booking (end date passed) stays completed and still needs a real change
    _past(b["id"])
    db = SessionLocal()
    db.get(Booking, uuid.UUID(b["id"])).status = "completed"
    db.commit()
    db.close()
    assert _patch(admin, b["id"]).status_code == 422
