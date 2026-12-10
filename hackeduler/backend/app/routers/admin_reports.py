"""Admin dashboard metrics and CSV/Excel exports."""
from __future__ import annotations

import csv
import io
import uuid
from collections import Counter, defaultdict
from datetime import date, timedelta

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import require_admin
from ..errors import bad_request
from ..models import (
    Booking,
    BookingConflict,
    BookingResourceLock,
    BookingStatus,
    BookingUtilization,
    Holiday,
    Implementation,
    LockStatus,
    Product,
    SecurityResource,
    User,
)
from ..schemas import booking_admin_out
from ..services import audit, availability, settings_service
from ..services.calendar_engine import WorkCalendar
from .common import commit

router = APIRouter(prefix="/api/admin", tags=["admin-reports"], dependencies=[Depends(require_admin)])


def _month_start(d: date) -> date:
    return d.replace(day=1)


def _next_month(d: date) -> date:
    return (d.replace(day=28) + timedelta(days=4)).replace(day=1)


def _tag_clause(db: Session, tag: str | None):
    """Bookings whose product or implementation carries the tag (case-insensitive); None when no tag is given."""
    if not tag or not tag.strip():
        return None
    want = tag.strip().lower()
    pids = [p.id for p in db.scalars(select(Product)).all() if want in {t.lower() for t in (p.tags or [])}]
    iids = [i.id for i in db.scalars(select(Implementation)).unique().all() if want in {t.lower() for t in (i.tags or [])}]
    return or_(Booking.product_id.in_(pids), Booking.implementation_id.in_(iids))


@router.get("/dashboard")
def dashboard(start: date | None = None, end: date | None = None, product_id: uuid.UUID | None = None,
              tag: str | None = Query(default=None, max_length=60), db: Session = Depends(get_db)):
    today = settings_service.org_today(db)
    start = start or _month_start(today - timedelta(days=150))
    end = end or (_next_month(_next_month(_month_start(today))) - timedelta(days=1)) + timedelta(days=150)
    if end < start or (end - start).days > 800:
        raise bad_request("Invalid date range (max ~2 years).")

    tag_clause = _tag_clause(db, tag)
    extra_filters = [f for f in (Booking.product_id == product_id if product_id else None, tag_clause) if f is not None]

    resources = list(db.scalars(select(SecurityResource).where(SecurityResource.deleted_at.is_(None)).order_by(SecurityResource.sequence_no)))
    active = [r for r in resources if r.is_active]
    rids = [r.id for r in resources]
    holidays = availability.load_holidays(db, min(start, today), max(end, today))
    leaves = availability.load_leave_dates(db, rids, min(start, today), max(end, today)) if rids else {}
    wk = availability.working_weekdays(db)

    # ---- today KPIs
    today_locks = db.execute(select(BookingResourceLock.resource_id, BookingResourceLock.lock_status)
                             .where(BookingResourceLock.work_date == today, availability.active_lock_clause(db))).all()
    occupied = {rid for rid, st in today_locks if st == LockStatus.CONFIRMED}
    reserved = {rid for rid, st in today_locks if st == LockStatus.PENDING} - occupied
    on_leave = [r for r in active if today in leaves.get(r.id, frozenset())]
    working_today = today.weekday() in wk and today not in holidays
    available_today = [r for r in active if working_today and r.id not in occupied and r.id not in reserved
                       and today not in leaves.get(r.id, frozenset())]

    # ---- utilisation (approved/completed confirmed locks vs capacity)
    used_rows = db.execute(
        select(BookingResourceLock.resource_id, BookingResourceLock.work_date, BookingResourceLock.booking_id)
        .join(Booking, Booking.id == BookingResourceLock.booking_id)
        .where(BookingResourceLock.work_date.between(start, end), BookingResourceLock.lock_status == LockStatus.CONFIRMED,
               Booking.status.in_([BookingStatus.APPROVED, BookingStatus.COMPLETED]),
               *extra_filters)
    ).all()
    # A completed booking counts the days actually worked (saved automatically at completion); every other approved
    # booking counts its planned days. Planned days of everything are kept for comparison.
    actual = {}
    for rid, bid, wd in db.execute(
            select(BookingUtilization.resource_id, BookingUtilization.booking_id, BookingUtilization.worked_dates)
            .join(Booking, Booking.id == BookingUtilization.booking_id)
            .where(Booking.status == BookingStatus.COMPLETED, *extra_filters)).all():
        actual[(rid, bid)] = [date.fromisoformat(x) for x in (wd or [])]
    actual_bookings = {bid for (_r, bid) in actual}
    used_by_month: Counter = Counter()
    used_by_resource: Counter = Counter()
    planned_by_month: Counter = Counter()
    actual_by_month: Counter = Counter()
    actual_by_resource: Counter = Counter()
    used_pairs = set()
    planned_pairs = set()
    for rid, d, bid in used_rows:
        if (rid, d) not in planned_pairs:
            planned_pairs.add((rid, d))
            planned_by_month[_month_start(d)] += 1
        if bid in actual_bookings:
            continue  # counted from the days actually worked, below
        if (rid, d) in used_pairs:
            continue  # forced overlaps count once
        used_pairs.add((rid, d))
        used_by_month[_month_start(d)] += 1
        used_by_resource[rid] += 1
    for (rid, _bid), days in actual.items():
        for d in days:
            if not (start <= d <= end) or (rid, d) in used_pairs:
                continue
            used_pairs.add((rid, d))
            used_by_month[_month_start(d)] += 1
            actual_by_month[_month_start(d)] += 1
            actual_by_resource[rid] += 1
            used_by_resource[rid] += 1
    cap_by_month: Counter = Counter()
    cap_by_resource: Counter = Counter()
    for r in active:
        cal = WorkCalendar(holidays=holidays, leave_dates=leaves.get(r.id, frozenset()), working_weekdays=wk)
        d = start
        while d <= end:
            if cal.is_eligible(d) and not r.inactive_on(d):
                cap_by_month[_month_start(d)] += 1
                cap_by_resource[r.id] += 1
            d += timedelta(days=1)
    months = []
    m = _month_start(start)
    while m <= end:
        months.append(m)
        m = _next_month(m)
    total_cap = sum(cap_by_month.values())
    # Utilisation = days actually worked on completed bookings / capacity (planned days are shown separately)
    total_used = sum(v for k, v in actual_by_resource.items() if k in {r.id for r in active})

    # ---- booking stats
    pf = extra_filters
    # dated bookings overlapping the range, plus undated (resource-less) bookings submitted in the range
    in_range = db.scalars(select(Booking).where(
        or_(and_(Booking.start_date <= end, Booking.end_date >= start),
            and_(Booking.start_date.is_(None), func.date(Booking.submitted_at).between(start, end))), *pf)).unique().all()
    status_counts = Counter(b.status for b in in_range)
    all_status = dict(db.execute(select(Booking.status, func.count()).where(*pf).group_by(Booking.status)).all())
    live = (BookingStatus.APPROVED, BookingStatus.PENDING, BookingStatus.COMPLETED)
    activity_counts = Counter(b.activity_name_snapshot for b in in_range if b.status in live)
    volume = dict(db.execute(
        select(func.date_trunc("month", Booking.submitted_at).label("m"), func.count())
        .where(func.date(Booking.submitted_at).between(start, end), *pf).group_by("m")).all())
    volume_by_month = defaultdict(int, {k.date().replace(day=1): v for k, v in volume.items()})

    # ---- product breakdown (all live bookings in range, with and without a resource)
    def booking_month(b: Booking) -> date:
        return _month_start(b.start_date or b.submitted_at.date())
    live_in_range = [b for b in in_range if b.status in live]
    product_names = {p.id: p.name for p in db.scalars(select(Product)).all()}
    pname = lambda b: product_names.get(b.product_id, "No product")  # noqa: E731
    by_product: dict[str, Counter] = defaultdict(Counter)
    for b in live_in_range:
        by_product[pname(b)]["total"] += 1
        by_product[pname(b)]["with_resource" if b.requires_resource else "without_resource"] += 1
    matrix: dict[str, Counter] = defaultdict(Counter)
    for b in live_in_range:
        matrix[pname(b)][booking_month(b)] += 1
    product_rows = sorted(by_product.items(), key=lambda kv: (-kv[1]["total"], kv[0]))
    impl_counts = Counter((pname(b), b.implementation.name if b.implementation else "—") for b in live_in_range)

    upcoming = db.scalars(select(Booking).where(Booking.status == BookingStatus.APPROVED, Booking.end_date >= today, *pf)
                          .order_by(Booking.start_date).limit(10)).unique().all()
    pending = db.scalars(select(Booking).where(Booking.status == BookingStatus.PENDING, *pf)
                         .order_by(Booking.submitted_at).limit(10)).unique().all()
    upcoming_holidays = db.scalars(select(Holiday).where(Holiday.holiday_date.between(today, today + timedelta(days=90)))
                                   .order_by(Holiday.holiday_date)).all()
    open_conflicts = db.scalar(select(func.count()).select_from(BookingConflict).where(BookingConflict.status == "open"))

    return {
        "range": {"start": start.isoformat(), "end": end.isoformat()},
        "today": today.isoformat(),
        "kpis": {
            "total_resources": len(resources),
            "active_resources": len(active),
            "available_today": len(available_today),
            "occupied_today": len(occupied),
            "reserved_today": len(reserved),
            "on_leave_today": len(on_leave),
            "pending_requests": all_status.get(BookingStatus.PENDING, 0),
            "approved": all_status.get(BookingStatus.APPROVED, 0),
            "rejected": all_status.get(BookingStatus.REJECTED, 0),
            "cancelled": all_status.get(BookingStatus.CANCELLED, 0),
            "completed": all_status.get(BookingStatus.COMPLETED, 0),
            "expired": all_status.get(BookingStatus.EXPIRED, 0),
            "unresolved_conflicts": open_conflicts,
            "utilization_pct": round(100 * total_used / total_cap, 1) if total_cap else 0.0,
            "bookings_without_resource": sum(1 for b in live_in_range if not b.requires_resource),
            "bookings_in_range": len(live_in_range),
            # same population and filters (date range, product) as "bookings in range"
            "pci_bookings": sum(1 for b in live_in_range if b.pci_dss_scope),
            "non_pci_bookings": sum(1 for b in live_in_range if not b.pci_dss_scope),
            "reports_shared": sum(1 for b in live_in_range if b.report_shared),
        },
        "engineers_on_leave_today": [{"resource": r.display_name, "engineer_name": r.engineer_name} for r in on_leave],
        "charts": {
            "monthly_utilization": [
                {"month": mm.strftime("%Y-%m"), "used_days": used_by_month[mm], "capacity_days": cap_by_month[mm],
                 "planned_days": planned_by_month[mm], "actual_days": actual_by_month[mm],
                 "planned_pct": round(100 * planned_by_month[mm] / cap_by_month[mm], 1) if cap_by_month[mm] else 0.0,
                 "utilization_pct": round(100 * actual_by_month[mm] / cap_by_month[mm], 1) if cap_by_month[mm] else 0.0}
                for mm in months],
            "activity_distribution": [{"activity": k, "count": v} for k, v in activity_counts.most_common()],
            "status_distribution": [{"status": s, "label": BookingStatus.LABELS[s], "count": status_counts.get(s, 0)}
                                    for s in BookingStatus.ALL],
            "resource_allocation": [
                {"resource": r.display_name, "engineer_name": r.engineer_name, "booked_days": used_by_resource[r.id],
                 "capacity_days": cap_by_resource[r.id], "is_active": r.is_active,
                 "utilization_pct": round(100 * used_by_resource[r.id] / cap_by_resource[r.id], 1) if cap_by_resource[r.id] else 0.0}
                for r in resources],
            "monthly_volume": [{"month": mm.strftime("%Y-%m"), "count": volume_by_month[mm]} for mm in months],
            "product_distribution": [{"product": k, "count": v["total"], "with_resource": v["with_resource"],
                                      "without_resource": v["without_resource"]} for k, v in product_rows],
            "product_month_matrix": {
                "months": [mm.strftime("%Y-%m") for mm in months],
                "rows": [{"product": k, "counts": [matrix[k][mm] for mm in months], "total": sum(matrix[k].values())}
                         for k, _ in product_rows],
            },
            "implementation_distribution": [{"product": p, "implementation": i, "count": c}
                                            for (p, i), c in impl_counts.most_common()],
        },
        "upcoming_bookings": [booking_admin_out(b) for b in upcoming],
        "pending_bookings": [booking_admin_out(b) for b in pending],
        "upcoming_holidays": [{"date": h.holiday_date.isoformat(), "name": h.name} for h in upcoming_holidays],
    }


EXPORT_COLUMNS = [
    ("Booking ID", lambda b: str(b.id)), ("Application Name", lambda b: b.application_name),
    ("Application Version", lambda b: b.application_version), ("Activity Type", lambda b: b.activity_name_snapshot),
    ("Duration (working days)", lambda b: b.duration_days if b.duration_days is not None else ""), ("PCI DSS Scope", lambda b: "Yes" if b.pci_dss_scope else "No"),
    ("Suitable to Scan", lambda b: "" if b.suitable_to_scan is None else "Yes" if b.suitable_to_scan else "No"),
    ("Product", lambda b: b.product.name if b.product else ""),
    ("Implementation", lambda b: b.implementation.name if b.implementation else ""),
    ("Resource", lambda b: b.resource.display_name if b.resource else "Not required"),
    ("Engineer", lambda b: b.resource.engineer_name if b.resource else ""),
    ("Start Date", lambda b: b.start_date.isoformat() if b.start_date else ""),
    ("End Date", lambda b: b.end_date.isoformat() if b.end_date else ""),
    ("Status", lambda b: BookingStatus.LABELS[b.status]), ("POC Name", lambda b: b.poc_name),
    ("POC Email", lambda b: b.poc_email), ("Requester", lambda b: b.requester.email),
    ("Submitted At", lambda b: b.submitted_at.isoformat()), ("Force Allocated", lambda b: "Yes" if b.is_force_allocated else "No"),
    ("Needs Review", lambda b: "Yes" if b.needs_review else "No"), ("Rejection Reason", lambda b: b.rejection_reason or ""),
    ("Cancellation Reason", lambda b: b.cancellation_reason or ""),
]


def _safe_cell(v):
    """Neutralise spreadsheet formula injection (CSV/Excel injection)."""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


@router.get("/reports/bookings.{fmt}")
def export_bookings(fmt: str, status: str | None = None, start: date | None = None, end: date | None = None,
                    resource_id: str | None = None, product_id: uuid.UUID | None = None,
                    tag: str | None = Query(None, max_length=60), pci: bool | None = None, report_shared: bool | None = None, report_type: str | None = Query(None, max_length=10),
                    scan: str | None = Query(None, pattern="^(yes|no|none)$"), limit: int = Query(10000, le=50000), db: Session = Depends(get_db),
                    admin: User = Depends(require_admin)):
    if fmt not in ("csv", "xlsx"):
        raise bad_request("Format must be csv or xlsx.")
    q = select(Booking)
    if status:
        q = q.where(Booking.status == status)
    if pci is not None:
        q = q.where(Booking.pci_dss_scope.is_(pci))
    if scan:
        q = q.where(Booking.suitable_to_scan.is_(None) if scan == "none" else Booking.suitable_to_scan.is_(scan == "yes"))
    if report_shared is not None:
        q = q.where(Booking.report_shared.is_(report_shared))
    if report_type:
        q = q.where(Booking.report_type == report_type)
    if start:
        q = q.where(or_(Booking.end_date >= start, and_(Booking.start_date.is_(None), func.date(Booking.submitted_at) >= start)))
    if end:
        q = q.where(or_(Booking.start_date <= end, and_(Booking.start_date.is_(None), func.date(Booking.submitted_at) <= end)))
    if product_id:
        q = q.where(Booking.product_id == product_id)
    tc = _tag_clause(db, tag)
    if tc is not None:
        q = q.where(tc)
    if resource_id:
        q = q.where(Booking.uses_resource(resource_id))
    rows = db.scalars(q.order_by(Booking.start_date.nulls_last(), Booking.submitted_at).limit(limit)).unique().all()
    audit.record(db, "report.exported", admin, entity_type="report", entity_id=f"bookings.{fmt}",
                 new={"rows": len(rows), "status": status, "start": start, "end": end})
    commit(db)
    header = [c for c, _ in EXPORT_COLUMNS]
    data = [[_safe_cell(fn(b)) for _, fn in EXPORT_COLUMNS] for b in rows]
    if fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(header)
        w.writerows(data)
        return StreamingResponse(iter([buf.getvalue().encode("utf-8-sig")]), media_type="text/csv",
                                 headers={"Content-Disposition": 'attachment; filename="bookings.csv"'})
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Bookings"
    ws.append(header)
    for row in data:
        ws.append(row)
    out = io.BytesIO()
    wb.save(out)
    out.seek(0)
    return StreamingResponse(out, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": 'attachment; filename="bookings.xlsx"'})
