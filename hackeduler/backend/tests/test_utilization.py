"""Days actually utilised: worked out automatically when a booking is completed; reflected in the dashboard."""
import uuid
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import SessionLocal
from app.main import app
from app.models import Booking, BookingUtilization

from .conftest import MON, booking_payload


def _approved(req1, admin, data):
    b = req1.post("/api/bookings", json=booking_payload(data, start=MON)).json()
    assert admin.post(f"/api/admin/bookings/{b['id']}/approve", json={"suitable_to_scan": True}).status_code == 200
    return b["id"]


def _util(bid):
    db = SessionLocal()
    try:
        return db.scalars(select(BookingUtilization).where(BookingUtilization.booking_id == uuid.UUID(bid))).all()
    finally:
        db.close()


def _set_completion_day(monkeypatch, day):
    from app.services import utilization
    real = utilization.record
    monkeypatch.setattr(utilization, "record", lambda db, b, completed_on=None: real(db, b, day))


def test_nothing_recorded_until_completed(req1, admin, data):
    bid = _approved(req1, admin, data)
    assert _util(bid) == []
    b = admin.get(f"/api/admin/bookings/{bid}").json()["booking"]
    assert b["days_utilized"] is None and b["days_planned"]


def test_completed_early_counts_fewer_days(req1, admin, data, monkeypatch):
    bid = _approved(req1, admin, data)
    planned = admin.get(f"/api/admin/bookings/{bid}").json()["booking"]["days_planned"]
    assert planned >= 3
    b = admin.get(f"/api/admin/bookings/{bid}").json()["booking"]
    _set_completion_day(monkeypatch, date.fromisoformat(b["start_date"]) + timedelta(days=1))     # day 2 of the work
    assert admin.post(f"/api/admin/bookings/{bid}/complete", json={}).status_code == 200
    rows = _util(bid)
    assert len(rows) == 1 and 1 <= rows[0].utilized_days < planned and rows[0].planned_days == planned
    out = admin.get(f"/api/admin/bookings/{bid}").json()["booking"]
    assert out["days_utilized"] == rows[0].utilized_days and out["days_planned"] == planned and out["completed_on"]
    assert admin.get(f"/api/admin/bookings/{bid}").json()["booking"]["utilization"][0]["utilized_days"] == rows[0].utilized_days
    assert req1.get(f"/api/bookings/{bid}").json()["days_utilized"] == rows[0].utilized_days


def test_completed_late_counts_more_days(req1, admin, data, monkeypatch):
    bid = _approved(req1, admin, data)
    b = admin.get(f"/api/admin/bookings/{bid}").json()["booking"]
    planned = b["days_planned"]
    _set_completion_day(monkeypatch, date.fromisoformat(b["end_date"]) + timedelta(days=7))
    assert admin.post(f"/api/admin/bookings/{bid}/complete", json={}).status_code == 200
    assert _util(bid)[0].utilized_days > planned


def test_spark_completion_records_days_too(req1, admin, data):
    bid = _approved(req1, admin, data)
    k = admin.post("/api/admin/integrations/spark/key").json()["api_key"]
    admin.put("/api/admin/integrations/spark", json={"complete_enabled": True})
    r = TestClient(app).post("/api/integrations/spark/bookings/status", headers={"X-API-Key": k}, json={"booking_id": bid, "status": "Completed"})
    assert r.status_code == 200 and len(_util(bid)) == 1 and _util(bid)[0].utilized_days >= 1


def test_dashboard_counts_actual_days_for_completed(req1, admin, data, monkeypatch):
    bid = _approved(req1, admin, data)
    b = admin.get(f"/api/admin/bookings/{bid}").json()["booking"]
    qs = f"?start={b['start_date'][:8]}01&end=2027-12-31"
    before = {m["month"]: m for m in admin.get("/api/admin/dashboard" + qs).json()["charts"]["monthly_utilization"]}
    month = b["start_date"][:7]
    assert before[month]["used_days"] == before[month]["planned_days"] >= b["days_planned"]
    _set_completion_day(monkeypatch, date.fromisoformat(b["start_date"]))                        # finished on day 1
    admin.post(f"/api/admin/bookings/{bid}/complete", json={})
    after = {m["month"]: m for m in admin.get("/api/admin/dashboard" + qs).json()["charts"]["monthly_utilization"]}
    assert after[month]["planned_days"] == before[month]["planned_days"]
    assert after[month]["used_days"] < before[month]["used_days"] and after[month]["actual_days"] >= 1


def test_utilisation_is_actual_over_capacity(req1, admin, data, monkeypatch):
    """Monthly and top-card utilisation = days actually worked on completed bookings / capacity (planned is separate)."""
    bid = _approved(req1, admin, data)
    b = admin.get(f"/api/admin/bookings/{bid}").json()["booking"]
    qs = f"?start={b['start_date'][:8]}01&end=2027-12-31"
    month = b["start_date"][:7]

    def snap():
        d = admin.get("/api/admin/dashboard" + qs).json()
        return d["kpis"], {m["month"]: m for m in d["charts"]["monthly_utilization"]}
    k0, m0 = snap()
    assert m0[month]["planned_days"] >= b["days_planned"] and m0[month]["actual_days"] == 0
    assert m0[month]["utilization_pct"] == 0.0 and k0["utilization_pct"] == 0.0          # nothing completed yet
    _set_completion_day(monkeypatch, date.fromisoformat(b["start_date"]))
    admin.post(f"/api/admin/bookings/{bid}/complete", json={})
    k1, m1 = snap()
    cap, act = m1[month]["capacity_days"], m1[month]["actual_days"]
    assert act >= 1 and m1[month]["utilization_pct"] == round(100 * act / cap, 1)
    assert m1[month]["planned_pct"] == round(100 * m1[month]["planned_days"] / cap, 1)
    total_cap = sum(m["capacity_days"] for m in m1.values())
    assert k1["utilization_pct"] == round(100 * sum(m["actual_days"] for m in m1.values()) / total_cap, 1)
