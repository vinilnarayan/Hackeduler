"""Read-only lookups, scoped to the signed-in user. The only way Hackie (rules or AI) reaches data.

Rules that hold for every lookup:
  * the user comes from the session, never from a parameter;
  * a requester sees what My Bookings shows (own bookings, ones naming them as POC, and - on request - their products');
  * an engineer sees approved/completed bookings that use their own resource, and their own leave;
  * an admin sees what the admin screens show;
  * nothing is written, and no secret (password, key, token) is ever selected.
"""
from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Callable

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from ..models import (Booking, BookingConflict, BookingStatus, Holiday, Product, ResourceLeave, SecurityResource, User)
from ..schemas import _days
from ..services import availability, settings_service

MAX_ROWS = 25
STATUS_WORDS = list(BookingStatus.ALL)


@dataclass
class Lookup:
    name: str
    description: str
    roles: tuple[str, ...]                 # "requester" | "resource" | "admin"
    params: dict[str, dict]                # JSON-schema properties (all optional)
    fn: Callable[[Session, User, dict], dict]
    source: str = ""


def role_of(user: User) -> str:
    return "admin" if user.is_admin else "resource" if user.is_resource else "requester"


class LookupError_(Exception):
    """A lookup was refused or its parameters are unusable. The message is safe to show the person."""


# ---------------------------------------------------------------- parameters

def _date(v: Any, label: str) -> date | None:
    if v in (None, ""):
        return None
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        raise LookupError_(f"'{v}' is not a valid date for {label}; use YYYY-MM-DD.") from None


def _range(p: dict, default_from: date, default_to: date, max_days: int = 800) -> tuple[date, date]:
    a, b = _date(p.get("date_from"), "date_from") or default_from, _date(p.get("date_to"), "date_to") or default_to
    if b < a:
        a, b = b, a
    if (b - a).days > max_days:
        raise LookupError_("That date range is too long; please ask for up to two years at a time.")
    return a, b


def _limit(p: dict) -> int:
    try:
        return max(1, min(int(p.get("limit") or 10), MAX_ROWS))
    except (TypeError, ValueError):
        return 10


def _today(db: Session) -> date:
    return settings_service.org_today(db)


def _fmt(d: date | None) -> str | None:
    return d.isoformat() if d else None


# ---------------------------------------------------------------- bookings

def _scope(db: Session, user: User, p: dict):
    """The bookings this person may see, as a SQL predicate list."""
    role = role_of(user)
    if role == "admin":
        return []
    if role == "resource":
        return [Booking.uses_resource(user.resource_id), Booking.status.in_((BookingStatus.APPROVED, BookingStatus.COMPLETED))]
    from ..routers.requester import _mine_clause, _visible          # same visibility as the My Bookings screen
    return [_visible(user) if p.get("scope") == "product" else _mine_clause(user)]


def _filters(db: Session, user: User, p: dict) -> list:
    where = list(_scope(db, user, p))
    st = p.get("status")
    if st:
        if st not in BookingStatus.ALL:
            raise LookupError_("Unknown status. Use one of: " + ", ".join(BookingStatus.ALL) + ".")
        where.append(Booking.status == st)
    text = (p.get("text") or "").strip()
    if text:
        like = f"%{text[:80]}%"
        where.append(or_(Booking.application_name.ilike(like), Booking.application_version.ilike(like), Booking.poc_name.ilike(like),
                         Booking.activity_name_snapshot.ilike(like)))
    a, b = _date(p.get("date_from"), "date_from"), _date(p.get("date_to"), "date_to")
    if a or b:
        a, b = a or date(2000, 1, 1), b or date(2100, 1, 1)
        where.append(and_(Booking.start_date <= b, Booking.end_date >= a))
    rep = p.get("report")
    if rep == "shared":
        where.append(Booking.report_shared.is_(True))
    elif rep == "not_shared":
        where.append(Booking.report_shared.is_(False))
        where.append(Booking.status == BookingStatus.COMPLETED)
    return where


def _engineers(b: Booking, role: str) -> list[str]:
    if b.status == BookingStatus.PENDING and role != "admin":
        return []                                         # never shown to a requester before approval
    return [r.engineer_name or r.display_name for r in ([b.resource] if b.resource else []) + list(b.extra_resources)]


def project(b: Booking, user: User) -> dict:
    """One booking as Hackie may describe it (the same facts the person's own booking screens show)."""
    role = role_of(user)
    days = _days(b)
    out = {
        "booking_id": str(b.id), "application": b.application_name, "version": b.application_version, "activity": b.activity_name_snapshot,
        "status": b.status, "status_label": BookingStatus.LABELS[b.status], "start_date": _fmt(b.start_date), "end_date": _fmt(b.end_date),
        "days_planned": days.get("days_planned"), "days_utilised": days.get("days_utilized"), "completed_on": _fmt(days.get("completed_on")),
        "engineers": _engineers(b, role), "poc_name": b.poc_name, "poc_email": b.poc_email,
        "requester": b.requester.full_name if b.requester else None, "product": b.product.name if b.product else None,
        "submitted": b.submitted_at.date().isoformat() if b.submitted_at else None, "comment": b.additional_comments,
        "report": {"shared": bool(b.report_shared), "type": b.report_type, "comments": b.report_comments, "link": b.report_url,
                   "shared_on": _fmt(b.report_shared_at.date()) if b.report_shared_at else None},
    }
    if b.rejection_reason:
        out["rejection_reason"] = b.rejection_reason
    if b.cancellation_reason:
        out["cancellation_reason"] = b.cancellation_reason
    return out


def search_bookings(db: Session, user: User, p: dict) -> dict:
    where = _filters(db, user, p)
    total = db.scalar(select(func.count()).select_from(select(Booking.id).where(*where).subquery())) or 0
    rows = db.scalars(select(Booking).where(*where).order_by(Booking.start_date.desc().nulls_last(), Booking.submitted_at.desc())
                      .limit(_limit(p))).unique().all()
    return {"total": total, "shown": len(rows), "bookings": [project(b, user) for b in rows], "filters": {k: v for k, v in p.items() if v}}


def booking_counts(db: Session, user: User, p: dict) -> dict:
    where = _filters(db, user, {k: v for k, v in p.items() if k != "status"})
    counts = dict(db.execute(select(Booking.status, func.count()).where(*where).group_by(Booking.status)).all())
    out = {"by_status": {s: counts.get(s, 0) for s in BookingStatus.ALL}, "total": sum(counts.values())}
    if role_of(user) == "admin":
        byp = db.execute(select(Product.name, func.count()).select_from(Booking).outerjoin(Product, Product.id == Booking.product_id)
                         .where(*where, Booking.status == BookingStatus.PENDING).group_by(Product.name)).all()
        out["pending_by_product"] = {(n or "No product"): c for n, c in byp}
    return out


def pending_work(db: Session, user: User, p: dict) -> dict:
    """Engineer: bookings to close and reports to share. Admin: approvals waiting, and the same for all engineers."""
    role, today = role_of(user), _today(db)
    live = Booking.deleted_at.is_(None)
    if role == "resource":
        base = [Booking.uses_resource(user.resource_id), Booking.pending_dismissed_at.is_(None), live]
    elif role == "admin":
        base = [Booking.pending_dismissed_at.is_(None), live]
    else:
        raise LookupError_("This is available to engineers and administrators. Ask about your bookings and their status instead.")
    to_complete = db.scalars(select(Booking).where(*base, Booking.status == BookingStatus.APPROVED, Booking.end_date < today)
                             .order_by(Booking.end_date).limit(_limit(p))).unique().all()
    to_report = db.scalars(select(Booking).where(*base, Booking.status == BookingStatus.COMPLETED, Booking.report_shared.is_not(True))
                           .order_by(Booking.end_date).limit(_limit(p))).unique().all()
    out: dict[str, Any] = {"to_mark_completed": [project(b, user) for b in to_complete], "reports_to_share": [project(b, user) for b in to_report]}
    if role == "admin":
        pend = db.scalars(select(Booking).where(Booking.status == BookingStatus.PENDING).order_by(Booking.submitted_at).limit(_limit(p))).unique().all()
        out["pending_approval"] = [project(b, user) for b in pend]
        out["pending_approval_total"] = db.scalar(select(func.count()).select_from(Booking).where(Booking.status == BookingStatus.PENDING)) or 0
        out["open_conflicts"] = db.scalar(select(func.count()).select_from(BookingConflict).where(BookingConflict.status == "open")) or 0
    return out


# ---------------------------------------------------------------- holidays and leave

def holidays(db: Session, user: User, p: dict) -> dict:
    today = _today(db)
    a, b = _range(p, today, today + timedelta(days=120), 800)
    rows = db.scalars(select(Holiday).where(Holiday.holiday_date.between(a, b)).order_by(Holiday.holiday_date).limit(60)).all()
    return {"from": _fmt(a), "to": _fmt(b), "holidays": [{"date": h.holiday_date.isoformat(), "weekday": h.holiday_date.strftime("%A"), "name": h.name} for h in rows]}


def _leave_row(lv: ResourceLeave, names: bool) -> dict:
    d = {"from": lv.start_date.isoformat(), "to": lv.end_date.isoformat(), "type": lv.leave_type or "Leave",
         "days": (lv.end_date - lv.start_date).days + 1}
    if names:
        d["engineer"] = lv.resource.engineer_name if lv.resource else None
    return d


def my_leave(db: Session, user: User, p: dict) -> dict:
    if role_of(user) != "resource" or user.resource_id is None:
        raise LookupError_("Leave is recorded for engineers. I can show your own leave only if you are an engineer.")
    today = _today(db)
    a, b = _range(p, today, today + timedelta(days=365), 800)
    rows = db.scalars(select(ResourceLeave).where(ResourceLeave.resource_id == user.resource_id, ResourceLeave.status == "active",
                                                  ResourceLeave.end_date >= a, ResourceLeave.start_date <= b)
                      .order_by(ResourceLeave.start_date)).unique().all()
    return {"from": _fmt(a), "to": _fmt(b), "leave": [_leave_row(r, False) for r in rows]}


def engineer_leave(db: Session, user: User, p: dict) -> dict:
    if role_of(user) != "admin":
        raise LookupError_("Other engineers' leave is only visible to administrators.")
    today = _today(db)
    a, b = _range(p, today, today + timedelta(days=14), 366)
    rows = db.scalars(select(ResourceLeave).where(ResourceLeave.status == "active", ResourceLeave.end_date >= a, ResourceLeave.start_date <= b)
                      .order_by(ResourceLeave.start_date)).unique().all()
    return {"from": _fmt(a), "to": _fmt(b), "leave": [_leave_row(r, True) for r in rows][:60]}


def engineer_availability(db: Session, user: User, p: dict) -> dict:
    if role_of(user) != "admin":
        raise LookupError_("Engineer availability is only visible to administrators. As a requester you can check the calendar when booking.")
    today = _today(db)
    nxt = today + timedelta(days=(7 - today.weekday()) % 7 or 7)           # next Monday
    a, b = _range(p, nxt, nxt + timedelta(days=4), 31)
    wk = availability.working_weekdays(db)
    holidays_ = availability.load_holidays(db, a, b)
    days = [a + timedelta(days=i) for i in range((b - a).days + 1)]
    days = [d for d in days if d.weekday() in wk and d not in holidays_]
    res = db.scalars(select(SecurityResource).where(SecurityResource.is_active.is_(True)).order_by(SecurityResource.display_name)).all()
    leaves = availability.load_leave_dates(db, [r.id for r in res], a, b)
    out = []
    for r in res:
        occ = availability.occupied_map(db, r.id, a, b)
        lv = leaves.get(r.id, frozenset())
        free = [d for d in days if d not in lv and d not in occ]
        out.append({"engineer": r.engineer_name, "resource": r.display_name, "working_days": len(days),
                    "free_days": len(free), "booked_days": sum(1 for d in days if d in occ and d not in lv),
                    "leave_days": sum(1 for d in days if d in lv), "free_dates": [d.isoformat() for d in free][:10]})
    return {"from": _fmt(a), "to": _fmt(b), "working_days": len(days), "engineers": out}


def utilisation(db: Session, user: User, p: dict) -> dict:
    if role_of(user) != "admin":
        raise LookupError_("Utilisation figures are only visible to administrators.")
    from ..routers import admin_reports
    today = _today(db)
    a, b = _range(p, date(today.year, today.month, 1) - timedelta(days=120), today + timedelta(days=60), 400)
    d = admin_reports.dashboard(start=a, end=b, product_id=None, tag=None, db=db)
    months = [m for m in d["charts"]["monthly_utilization"] if m["capacity_days"] or m["planned_days"] or m["actual_days"]]
    return {"from": _fmt(a), "to": _fmt(b), "overall_utilisation_pct": d["kpis"]["utilization_pct"],
            "how": "Utilisation = actual days worked on completed bookings / capacity days", "months": months}


# ---------------------------------------------------------------- registry

_DATES = {"date_from": {"type": "string", "description": "YYYY-MM-DD"}, "date_to": {"type": "string", "description": "YYYY-MM-DD"}}
_BOOKING_PARAMS = {
    "status": {"type": "string", "enum": STATUS_WORDS, "description": "Booking status."},
    "text": {"type": "string", "description": "Part of an application name, version, POC name or activity."},
    "report": {"type": "string", "enum": ["shared", "not_shared"], "description": "not_shared = completed but no report shared yet."},
    "scope": {"type": "string", "enum": ["mine", "product"], "description": "Requesters only: 'product' also includes colleagues' bookings of their products."},
    "limit": {"type": "integer", "description": f"Rows to return (max {MAX_ROWS})."}, **_DATES}

LOOKUPS: dict[str, Lookup] = {l.name: l for l in [
    Lookup("search_bookings", "List bookings the person may see (status, dates, engineers, POC, days, report and comments). Filter by status, text, dates or report.",
           ("requester", "resource", "admin"), _BOOKING_PARAMS, search_bookings, "Bookings"),
    Lookup("booking_counts", "Count bookings by status (admins also get pending approvals per product). Optional text/date filters.",
           ("requester", "resource", "admin"), {k: v for k, v in _BOOKING_PARAMS.items() if k != "limit"}, booking_counts, "Bookings"),
    Lookup("pending_work", "Engineers: bookings to mark completed and reports to share. Admins: approvals waiting plus the same for all engineers, and open conflicts.",
           ("resource", "admin"), {"limit": {"type": "integer"}}, pending_work, "Pending work"),
    Lookup("holidays", "Public holidays in a date range (default: next 120 days).", ("requester", "resource", "admin"), _DATES, holidays, "Holidays"),
    Lookup("my_leave", "The engineer's own leave (default: the next year).", ("resource",), _DATES, my_leave, "My leave"),
    Lookup("engineer_leave", "All engineers' leave in a range (default: next 14 days).", ("admin",), _DATES, engineer_leave, "Leave"),
    Lookup("engineer_availability", "Which engineers are free, booked or on leave in a range (default: next Monday to Friday).", ("admin",), _DATES,
           engineer_availability, "Resources, approved bookings, leave"),
    Lookup("utilisation", "Monthly planned vs actual days, capacity and utilisation % (actual / capacity).", ("admin",), _DATES, utilisation, "Dashboard"),
]}


def for_role(role: str) -> list[Lookup]:
    return [l for l in LOOKUPS.values() if role in l.roles]


def run(db: Session, user: User, name: str, params: dict | None) -> dict:
    """Run one lookup as ``user``. Raises LookupError_ (safe message) if it is unknown, not for this role, or the parameters are bad."""
    lk = LOOKUPS.get(name)
    if lk is None:
        raise LookupError_("I don't have a lookup for that.")
    if role_of(user) not in lk.roles:
        raise LookupError_("That information isn't available to your account.")
    clean = {k: v for k, v in (params or {}).items() if k in lk.params and v not in (None, "")}
    return lk.fn(db, user, clean)
