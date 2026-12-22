"""Bookings are no longer completed automatically: the engineer gets a list of ended-but-open bookings and closes them."""
import uuid
from datetime import date, timedelta

from sqlalchemy import select

from app import worker
from app.db import SessionLocal
from app.models import AuditLog, Booking

from .conftest import MON, PASSWORD, Api, booking_payload


def _ended(admin, data, days_ago=3, week=0):
    b = admin.post("/api/admin/bookings", json=booking_payload(data, start=MON + timedelta(days=7 * week))).json()
    db = SessionLocal()
    bk = db.get(Booking, uuid.UUID(b["id"]))
    bk.start_date, bk.end_date = date.today() - timedelta(days=days_ago + 4), date.today() - timedelta(days=days_ago)
    db.commit()
    db.close()
    return b


def _eng(admin, data, email="eng1@test.local", idx=0):
    admin.post("/api/admin/users", json={"email": email, "full_name": "Eng One", "password": PASSWORD, "role": "resource",
                                         "resource_id": str(data["resources"][idx].id)})
    return Api(email)


def _status(bid):
    db = SessionLocal()
    s = db.get(Booking, uuid.UUID(bid)).status
    db.close()
    return s


def test_worker_no_longer_completes_ended_bookings(admin, data):
    b = _ended(admin, data)
    assert "completed" not in worker.run_once()
    assert _status(b["id"]) == "approved"
    assert "completed" not in admin.post("/api/admin/jobs/run").json()
    assert _status(b["id"]) == "approved"


def test_engineer_sees_only_their_ended_open_bookings(admin, data):
    mine = _ended(admin, data, 3)
    future = admin.post("/api/admin/bookings", json=booking_payload(data, start=MON + timedelta(days=28))).json()   # not ended (2027)
    eng = _eng(admin, data)
    r = eng.get("/api/resource/pending-completion")
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["count"] == 1 and out["items"][0]["id"] == mine["id"] and out["items"][0]["days_ago"] == 3
    assert future["id"] not in [x["id"] for x in out["items"]]
    assert _eng(admin, data, "eng2@test.local", 1).get("/api/resource/pending-completion").json()["count"] == 0


def test_engineer_marks_completed_audited_and_cannot_close_unfinished_or_foreign(admin, data):
    b = _ended(admin, data)
    future = admin.post("/api/admin/bookings", json=booking_payload(data, start=MON + timedelta(days=28))).json()
    eng = _eng(admin, data)
    stranger = _eng(admin, data, "eng2@test.local", 1)
    assert stranger.post(f"/api/resource/bookings/{b['id']}/complete").status_code == 404
    assert eng.post(f"/api/resource/bookings/{future['id']}/complete").status_code == 422   # not ended: a comment is required
    r = eng.post(f"/api/resource/bookings/{b['id']}/complete")
    assert r.status_code == 200 and r.json()["status"] == "completed"
    assert eng.post(f"/api/resource/bookings/{b['id']}/complete").status_code == 409        # already completed
    assert eng.get("/api/resource/pending-completion").json()["count"] == 0
    db = SessionLocal()
    a = db.scalars(select(AuditLog).where(AuditLog.action == "booking.completed")).all()
    db.close()
    assert len(a) == 1 and a[0].new_value["status"] == "completed"
    assert admin.get(f"/api/admin/bookings/{b['id']}").json()["status_history"][-1]["to_status"] == "completed"


def test_mark_all_and_admin_can_close_any(admin, data):
    one = _ended(admin, data, 2)
    eng = _eng(admin, data)
    assert eng.post("/api/resource/pending-completion/complete-all").json() == {"completed": 1}
    assert _status(one["id"]) == "completed"
    third = _ended(admin, data, 5, week=10)
    assert admin.post(f"/api/admin/bookings/{third['id']}/complete").status_code == 200


def test_today_activity_lists_only_todays_reservation_days(admin, data):
    from app.models import BookingResourceLock
    b = admin.post("/api/admin/bookings", json=booking_payload(data, start=MON)).json()
    other = admin.post("/api/admin/bookings", json=booking_payload(data, start=MON + timedelta(days=28))).json()
    db = SessionLocal()
    for x in (b, other):
        for l in db.scalars(select(BookingResourceLock).where(BookingResourceLock.booking_id == uuid.UUID(x["id"]))).all():
            l.work_date = l.work_date - (MON - date.today()) if x is b else l.work_date
    db.commit()
    db.close()
    eng = _eng(admin, data)
    out = eng.get("/api/resource/today").json()
    assert out["date"] == date.today().isoformat() and [i["id"] for i in out["items"]] == [b["id"]] and out["on_leave"] is None
    assert _eng(admin, data, "eng2@test.local", 1).get("/api/resource/today").json()["items"] == []


def test_engineer_completes_early_only_with_a_comment(admin, data):
    from app.models import BookingUtilization
    future = admin.post("/api/admin/bookings", json=booking_payload(data, start=MON + timedelta(days=28))).json()
    pending = admin.post("/api/admin/bookings", json=booking_payload(data, start=MON + timedelta(days=60), resource_idx=1)).json()
    eng = _eng(admin, data)
    url = f"/api/resource/bookings/{future['id']}/complete"
    for body in (None, {}, {"note": ""}, {"note": "   "}, {"note": "ab"}):
        r = eng.post(url, json=body) if body is not None else eng.post(url)
        assert r.status_code == 422 and r.json()["error"]["code"] == "completion_note_required", r.text
    assert _status(future["id"]) == "approved"
    assert eng.post(url, json={"note": "x" * 2001}).status_code == 422
    r = eng.post(url, json={"note": "Scope was smaller than planned"})
    assert r.status_code == 200 and r.json()["status"] == "completed"
    db = SessionLocal()
    a = db.scalars(select(AuditLog).where(AuditLog.action == "booking.completed", AuditLog.booking_id == uuid.UUID(future["id"]))).all()
    u = db.scalars(select(BookingUtilization).where(BookingUtilization.booking_id == uuid.UUID(future["id"]))).all()
    db.close()
    assert a and a[0].reason.startswith("Completed early (planned end ") and "Scope was smaller than planned" in a[0].reason
    assert u and u[0].utilized_days <= u[0].planned_days
    # someone else's booking is a 404 whatever the comment; an already-completed one a 409
    assert _eng(admin, data, "eng2@test.local", 1).post(url, json={"note": "trying it on"}).status_code == 404
    assert eng.post(url, json={"note": "again please"}).status_code == 409
    assert admin.post(f"/api/admin/bookings/{pending['id']}/complete", json={}).status_code == 200   # admin: no comment needed


def test_ended_booking_still_completes_without_a_comment(admin, data):
    b = _ended(admin, data)
    assert _eng(admin, data).post(f"/api/resource/bookings/{b['id']}/complete").status_code == 200


def test_engineer_can_conclude_without_completing_then_complete_later(admin, data, req1):
    from app.models import AuditLog
    b = admin.post("/api/admin/bookings", json=booking_payload(data, start=MON + timedelta(days=28))).json()   # still ahead
    eng = _eng(admin, data)
    url = f"/api/resource/bookings/{b['id']}/conclude"
    for body in ({}, {"note": ""}, {"note": "  "}, {"note": "ab"}):
        r = eng.post(url, json=body)
        assert r.status_code == 422 and r.json()["error"]["code"] == "conclusion_note_required", r.text
    assert _eng(admin, data, "eng2@test.local", 1).post(url, json={"note": "not my booking"}).status_code == 404
    r = eng.post(url, json={"note": "Report waiting for client input"})
    assert r.status_code == 200 and r.json()["status"] == "approved" and r.json()["concluded_note"] == "Report waiting for client input"
    assert eng.post(url, json={"note": "again please"}).status_code == 409
    assert _status(b["id"]) == "approved"                                          # status unchanged
    row = [x for x in eng.get("/api/resource/bookings").json()["items"] if x["id"] == b["id"]][0]
    assert row["concluded_at"] and row["concluded_note"] == "Report waiting for client input"
    assert admin.get(f"/api/admin/bookings/{b['id']}").json()["booking"]["concluded_note"]
    # it is a pending "complete" item for the engineer and the admin even though the end date is ahead
    mine = eng.get("/api/resource/pending-actions").json()
    assert mine["counts"]["complete"] == 1 and mine["engineers"][0]["items"][0]["concluded"] is True
    assert admin.get("/api/admin/pending-actions").json()["counts"]["complete"] == 1
    db = SessionLocal()
    assert db.query(AuditLog).filter(AuditLog.action == "booking.concluded", AuditLog.booking_id == uuid.UUID(b["id"])).count() == 1
    db.close()
    # completing later needs no new comment, even before the planned end date
    assert eng.post(f"/api/resource/bookings/{b['id']}/complete").status_code == 200
    assert _status(b["id"]) == "completed"
    assert eng.post(url, json={"note": "too late now"}).status_code == 409         # only approved bookings can be concluded


def test_engineer_list_never_shows_cancelled_rejected_pending_and_is_sorted_by_date(admin, data, req1):
    eng = _eng(admin, data)
    later = admin.post("/api/admin/bookings", json=booking_payload(data, start=MON + timedelta(days=35))).json()
    sooner = admin.post("/api/admin/bookings", json=booking_payload(data, start=MON + timedelta(days=21), application_name="Sooner")).json()
    cancelled = admin.post("/api/admin/bookings", json=booking_payload(data, start=MON + timedelta(days=49), application_name="Gone")).json()
    assert admin.post(f"/api/admin/bookings/{cancelled['id']}/cancel", json={"reason": "not needed"}).status_code == 200
    pend = req1.post("/api/bookings", json=booking_payload(data, start=MON + timedelta(days=63), application_name="Waiting"))
    items = eng.get("/api/resource/bookings").json()["items"]
    assert [i["id"] for i in items] == [sooner["id"], later["id"]]                 # ascending by start date, nothing else
    assert {i["status"] for i in items} <= {"approved", "completed"}


def test_admin_bookings_tabs_counts_and_conclude(admin, data, req1):
    a = admin.post("/api/admin/bookings", json=booking_payload(data, start=MON + timedelta(days=35), application_name="OpenApp")).json()
    b = admin.post("/api/admin/bookings", json=booking_payload(data, start=MON + timedelta(days=21), application_name="DoneApp")).json()
    c = admin.post("/api/admin/bookings", json=booking_payload(data, start=MON + timedelta(days=49), application_name="GoneApp")).json()
    admin.post(f"/api/admin/bookings/{b['id']}/complete", json={})
    admin.post(f"/api/admin/bookings/{c['id']}/cancel", json={"reason": "not needed"})
    pend = req1.post("/api/bookings", json=booking_payload(data, start=MON + timedelta(days=63), application_name="PendApp"))
    assert pend.status_code == 201, pend.text
    def names(**q): return [x["application_name"] for x in admin.get("/api/admin/bookings", params=q).json()["items"]]
    assert set(names(tab="open")) == {"OpenApp", "PendApp"}
    assert names(tab="completed") == ["DoneApp"] and names(tab="closed") == ["GoneApp"]
    assert names(tab="open", status="approved") == ["OpenApp"] and names(tab="open", status="cancelled") == []
    j = admin.get("/api/admin/bookings", params={"tab": "closed"}).json()
    assert j["tab_counts"] == {"open": 2, "completed": 1, "closed": 1}               # counts ignore the chosen tab
    assert j["total"] == 1 and j["summary"]["total"] == 4                            # list = the tab; chips = the whole match
    assert admin.get("/api/admin/bookings", params={"status": "cancelled"}).json()["tab_counts"] == {"open": 0, "completed": 0, "closed": 1}
    assert admin.get("/api/admin/bookings", params={"tab": "nonsense"}).status_code == 422
    assert names(q="OpenApp")  == ["OpenApp"] and admin.get("/api/admin/bookings", params={"q": "OpenApp", "tab": "completed"}).json()["tab_counts"] == {"open": 1, "completed": 0, "closed": 0}
    # the admin can also mark a booking concluded (comment required); it stays in the Upcoming / In progress tab
    url = f"/api/admin/bookings/{a['id']}/conclude"
    assert admin.post(url, json={"note": "x"}).status_code == 422
    r = admin.post(url, json={"note": "Waiting for the client"})
    assert r.status_code == 200 and r.json()["status"] == "approved"
    row = [x for x in admin.get("/api/admin/bookings", params={"tab": "open"}).json()["items"] if x["id"] == a["id"]][0]
    assert row["concluded_note"] == "Waiting for the client" and row["status"] == "approved"
    assert admin.post(url, json={"note": "again again"}).status_code == 409
