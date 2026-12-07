"""Days actually utilised, worked out automatically when a booking is completed (nobody types them).

Per engineer of the booking: the working days (weekends, holidays and that engineer's leave are skipped) from the
engineer's planned start to the day the booking was completed. Completed early -> fewer days than planned; completed
after the planned end -> more. At least one day. Saved at completion so later calendar edits do not change it.
"""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..models import Booking, BookingResourceLock, BookingUtilization, LockStatus
from . import availability, settings_service
from .calendar_engine import WorkCalendar

MAX_SPAN_DAYS = 400


def record(db: Session, b: Booking, completed_on: date | None = None) -> list[BookingUtilization]:
    completed_on = completed_on or settings_service.org_today(db)
    resources = ([b.resource] if b.resource else []) + [r for r in b.extra_resources if not b.resource or r.id != b.resource.id]
    if not resources:
        return []                                   # a booking without a security resource has no resource days
    locks = db.execute(select(BookingResourceLock.resource_id, BookingResourceLock.work_date).where(
        BookingResourceLock.booking_id == b.id, BookingResourceLock.lock_status.in_(LockStatus.ACTIVE))).all()
    planned: dict = {}
    for rid, d in locks:
        planned.setdefault(rid, set()).add(d)
    db.execute(delete(BookingUtilization).where(BookingUtilization.booking_id == b.id))
    wk = availability.working_weekdays(db)
    out: list[BookingUtilization] = []
    for r in resources:
        days = planned.get(r.id) or set()
        start = min(days) if days else b.start_date
        if start is None:
            continue
        end = min(max(completed_on, start), start + timedelta(days=MAX_SPAN_DAYS))
        cal = WorkCalendar(holidays=availability.load_holidays(db, start, end),
                           leave_dates=availability.load_leave_dates(db, [r.id], start, end)[r.id], working_weekdays=wk)
        worked = []
        d = start
        while d <= end:
            if cal.is_eligible(d):
                worked.append(d)
            d += timedelta(days=1)
        if not worked:                              # at least one day
            worked = [start]
        row = BookingUtilization(booking_id=b.id, resource_id=r.id, planned_days=len(days) or (b.duration_days or len(worked)),
                                 utilized_days=len(worked), worked_from=start, worked_until=completed_on,
                                 worked_dates=[w.isoformat() for w in worked])
        db.add(row)
        out.append(row)
    db.flush()
    return out
