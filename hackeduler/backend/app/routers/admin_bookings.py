"""Admin booking management, Force Allocate, conflicts, change requests and audit.

The router-level ``require_admin`` dependency guarantees every route here
(including all Force Allocate paths) rejects non-admins with 403. The booking
service re-checks the role as defence in depth.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import require_admin
from ..errors import bad_request, conflict, not_found
from ..models import (
    AuditLog,
    Booking,
    BookingChangeRequest,
    BookingConflict,
    BookingResourceLock,
    BookingStatus,
    BookingStatusHistory,
    EmailNotificationLog,
    Product,
    ResourceLeave,
    SecurityResource,
    User,
)
from ..schemas import (
    DismissIn,
    AdminAvailabilityQuery,
    AdminRangeQuery,
    AdminBookingCreate,
    ApproveIn,
    AuditOut,
    BookingModify,
    SendEmailIn,
    CancelIn,
    ChangeDecisionIn,
    CompleteIn,
    ConflictResolveIn,
    ForceIn,
    RejectIn,
    ReportIn,
    booking_admin_out,
)
from ..services import audit, availability, booking_service, conflicts, initiation, notifications, reports
from ..services.booking_service import ForceOptions
from ..services.calendar_engine import SchedulingError
from .common import commit

router = APIRouter(prefix="/api/admin", tags=["admin-bookings"], dependencies=[Depends(require_admin)])


def _force(f: ForceIn | None) -> ForceOptions | None:
    return ForceOptions(confirm=f.confirm, reason=f.reason) if f else None


def _open_conflicts(db: Session, booking_id: uuid.UUID) -> int:
    return db.scalar(select(func.count()).select_from(BookingConflict).where(
        BookingConflict.status == "open",
        or_(BookingConflict.booking_id == booking_id, BookingConflict.conflicting_booking_id == booking_id))) or 0


def _pending_cr(db: Session, booking_id: uuid.UUID) -> dict | None:
    cr = db.scalars(select(BookingChangeRequest).where(BookingChangeRequest.booking_id == booking_id,
                                                       BookingChangeRequest.status == "pending")).first()
    return _cr_out(cr) if cr else None


def _cr_out(cr: BookingChangeRequest) -> dict:
    return {"id": str(cr.id), "booking_id": str(cr.booking_id), "request_type": cr.request_type, "reason": cr.reason,
            "proposed_start_date": cr.proposed_start_date.isoformat() if cr.proposed_start_date else None,
            "proposed_resource_id": str(cr.proposed_resource_id) if cr.proposed_resource_id else None,
            "status": cr.status, "decided_by": str(cr.decided_by) if cr.decided_by else None,
            "decided_at": cr.decided_at.isoformat() if cr.decided_at else None, "decision_note": cr.decision_note,
            "created_at": cr.created_at.isoformat(),
            "requested_by_name": cr.requested_by_user.full_name if cr.requested_by_user else None,
            "booking": {"application_name": cr.booking.application_name, "status": cr.booking.status,
                        "start_date": cr.booking.start_date.isoformat() if cr.booking.start_date else None,
                        "end_date": cr.booking.end_date.isoformat() if cr.booking.end_date else None,
                        "resource_display_name": cr.booking.resource.display_name if cr.booking.resource else None,
                        "engineer_name": cr.booking.resource.engineer_name if cr.booking.resource else None,
                        "requester_name": cr.booking.requester.full_name}}


def _out(db: Session, b: Booking):
    out = booking_admin_out(b, _pending_cr(db, b.id), _open_conflicts(db, b.id))
    upd: dict = {"initiation_email": initiation.status(db, b)}
    if b.extra_resources:   # each additional resource's own days, so the Modify form can show / keep a split
        from ..models import BookingResourceLock
        from sqlalchemy import func
        rows = {r.resource_id: r for r in db.execute(
            select(BookingResourceLock.resource_id, func.min(BookingResourceLock.work_date).label("s"),
                   func.max(BookingResourceLock.work_date).label("e"), func.count().label("n"))
            .where(BookingResourceLock.booking_id == b.id, BookingResourceLock.lock_status.in_(("pending", "confirmed")))
            .group_by(BookingResourceLock.resource_id))}
        upd["extra_resources"] = [{**x, "start_date": rows[uuid.UUID(x["id"])].s.isoformat() if uuid.UUID(x["id"]) in rows else None,
                                   "end_date": rows[uuid.UUID(x["id"])].e.isoformat() if uuid.UUID(x["id"]) in rows else None,
                                   "working_days": rows[uuid.UUID(x["id"])].n if uuid.UUID(x["id"]) in rows else None}
                                  for x in out.extra_resources]
    return out.model_copy(update=upd)


# =============================================================== calendar
@router.get("/calendar")
def admin_calendar(start: date, end: date, activity_type_id: uuid.UUID | None = None, db: Session = Depends(get_db),
                   admin: User = Depends(require_admin)):
    from ..models import ActivityType

    duration = None
    if activity_type_id:
        a = db.get(ActivityType, activity_type_id)
        duration = a.base_duration_days if a else None
    try:
        grid = availability.calendar_grid(db, start, end, viewer_id=admin.id, admin=True, activity_duration=duration)
    except SchedulingError as e:
        raise bad_request(e.message, e.code)
    leaves = db.scalars(select(ResourceLeave).where(ResourceLeave.status == "active", ResourceLeave.start_date <= end,
                                                    ResourceLeave.end_date >= start)).unique().all()
    grid["leaves"] = [{"id": str(lv.id), "resource_id": str(lv.resource_id), "start_date": lv.start_date.isoformat(),
                       "end_date": lv.end_date.isoformat(), "leave_type": lv.leave_type, "reason": lv.reason}
                      for lv in leaves]
    bookings = db.scalars(select(Booking).where(Booking.start_date <= end, Booking.end_date >= start)
                          .order_by(Booking.start_date)).unique().all()
    grid["bookings"] = [_out(db, b).model_dump(mode="json") for b in bookings]
    grid["open_conflicts"] = db.scalar(select(func.count()).select_from(BookingConflict).where(BookingConflict.status == "open"))
    return grid


# =============================================================== bookings
# Sortable columns of the bookings list (applied before paging, so the whole result set is ordered).
# The Bookings screen tabs: not completed (incl. concluded) / completed / released without work.
_TABS = {"open": (BookingStatus.PENDING, BookingStatus.APPROVED), "completed": (BookingStatus.COMPLETED,),
         "closed": (BookingStatus.CANCELLED, BookingStatus.REJECTED, BookingStatus.EXPIRED)}

_SORTS = {
    "id": lambda: Booking.id, "application": lambda: func.lower(Booking.application_name),
    "version": lambda: Booking.application_version, "activity": lambda: func.lower(Booking.activity_name_snapshot),
    "pci": lambda: Booking.pci_dss_scope, "scan": lambda: Booking.suitable_to_scan, "dates": lambda: Booking.start_date, "poc": lambda: func.lower(Booking.poc_name),
    "submitted": lambda: Booking.submitted_at, "status": lambda: Booking.status,
    "report": lambda: case((Booking.report_shared.is_(True), func.coalesce(Booking.report_type, "Shared")), else_=None),
    "product": lambda: select(func.lower(Product.name)).where(Product.id == Booking.product_id).scalar_subquery(),
    "resource": lambda: select(func.lower(SecurityResource.display_name)).where(SecurityResource.id == Booking.resource_id).scalar_subquery(),
    "requester": lambda: select(func.lower(User.full_name)).where(User.id == Booking.requester_id).scalar_subquery(),
}


@router.post("/bookings/send-email")
def send_email(body: SendEmailIn, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    """Send one email per selected booking to that booking's POC(s), the admin notification recipients in Cc."""
    try:
        notifications.validate_template(body.subject, body.message)        # unknown {{placeholders}} are rejected
    except ValueError as e:
        raise bad_request(str(e))
    ids = list(dict.fromkeys(body.booking_ids))
    found = {b.id: b for b in db.scalars(select(Booking).where(Booking.id.in_(ids))).unique()}
    if len(found) != len(ids):
        raise not_found("Booking")
    queued, skipped = 0, []
    for bid in ids:
        b = found[bid]
        row = notifications.send_admin_message(db, b, body.subject, body.message, body.importance, admin.full_name)
        if row is None:
            skipped.append({"booking_id": str(b.id), "application_name": b.application_name, "reason": "no POC email address"})
            continue
        queued += 1
        audit.record(db, "booking.admin_email", admin, entity_type="booking", entity_id=b.id, booking_id=b.id,
                     new={"subject": row.subject, "to": row.recipient, "cc": row.cc, "importance": body.importance}, reason=None)
    commit(db)
    return {"queued": queued, "skipped": skipped}


@router.post("/bookings/{booking_id}/conclude")
def conclude(booking_id: uuid.UUID, body: CompleteIn, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    """Mark an approved booking "concluded but not completed" on the engineer's behalf (comment required)."""
    b = booking_service.conclude(db, admin, booking_id, body.note)
    commit(db)
    return {"id": str(b.id), "status": b.status, "concluded_at": b.concluded_at, "concluded_note": b.concluded_note}


@router.get("/bookings")
def list_bookings(
    status: str | None = None, resource_id: uuid.UUID | None = None, activity_type_id: uuid.UUID | None = None,
    q: str | None = Query(None, max_length=100), start: date | None = None, end: date | None = None,
    needs_review: bool | None = None, pci: bool | None = None, report_shared: bool | None = None,
    report_type: str | None = Query(None, max_length=10), scan: str | None = Query(None, pattern="^(yes|no|none)$"),
    sort_by: str | None = Query(None, max_length=20), sort_dir: str = Query("asc", pattern="^(asc|desc)$"), limit: int = Query(200, le=1000), offset: int = 0,
    product_id: uuid.UUID | None = None, implementation_id: uuid.UUID | None = None, requires_resource: bool | None = None,
    include_deleted: bool = False, tab: str | None = Query(None, pattern="^(open|completed|closed)$"),
    db: Session = Depends(get_db),
):
    if include_deleted:
        db.info["include_deleted"] = True        # admin view of deleted bookings (greyed in the screen)
    stmt = select(Booking)
    if product_id:
        stmt = stmt.where(Booking.product_id == product_id)
    if implementation_id:
        stmt = stmt.where(Booking.implementation_id == implementation_id)
    if requires_resource is not None:
        stmt = stmt.where(Booking.requires_resource.is_(requires_resource))
    if resource_id:
        stmt = stmt.where(Booking.uses_resource(resource_id))
    if activity_type_id:
        stmt = stmt.where(Booking.activity_type_id == activity_type_id)
    if start:
        stmt = stmt.where(Booking.end_date >= start)
    if end:
        stmt = stmt.where(Booking.start_date <= end)
    if needs_review is not None:
        stmt = stmt.where(Booking.needs_review.is_(needs_review))
    if pci is not None:
        stmt = stmt.where(Booking.pci_dss_scope.is_(pci))
    if scan:
        stmt = stmt.where(Booking.suitable_to_scan.is_(None) if scan == "none" else Booking.suitable_to_scan.is_(scan == "yes"))
    if report_shared is not None:
        stmt = stmt.where(Booking.report_shared.is_(report_shared))
    if report_type:
        if report_type not in reports.REPORT_TYPES:
            raise bad_request("Invalid report type filter.")
        stmt = stmt.where(Booking.report_type == report_type)
    if q:
        like = f"%{q}%"
        conds = [Booking.application_name.ilike(like), Booking.application_version.ilike(like), Booking.poc_name.ilike(like), Booking.poc_email.ilike(like)]
        try:
            conds.append(Booking.id == uuid.UUID(q))
        except ValueError:
            pass
        stmt = stmt.where(or_(*conds))
    # The search criteria (status included) are common to all tabs: the tab counts and the summary chips cover the whole match,
    # the list itself only the chosen tab.
    if status:
        if status not in BookingStatus.ALL:
            raise bad_request("Invalid status filter.")
        stmt = stmt.where(Booking.status == status)
    whole = stmt.subquery()
    by_status = dict(db.execute(select(whole.c.status, func.count()).group_by(whole.c.status)).all())
    tab_counts = {t: sum(by_status.get(x, 0) for x in sts) for t, sts in _TABS.items()}
    all_n, pci_n, shared_n = db.execute(select(
        func.count(), func.count().filter(whole.c.pci_dss_scope.is_(True)), func.count().filter(whole.c.report_shared.is_(True)))
        .select_from(whole)).one()
    if tab:
        stmt = stmt.where(Booking.status.in_(_TABS[tab]))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    order = [Booking.submitted_at.desc()]                                  # default: newest first
    if sort_by:
        if sort_by not in _SORTS:
            raise bad_request("Invalid sort column.")
        col = _SORTS[sort_by]()
        col = col.asc() if sort_dir == "asc" else col.desc()
        order = [col.nulls_last(), Booking.submitted_at.desc(), Booking.id]
    rows = db.scalars(stmt.order_by(*order).limit(limit).offset(offset)).unique().all()
    # Counts cover EVERYTHING that matches the filters (not just this page).
    return {"total": total, "items": [_out(db, b) for b in rows],
            "summary": {"total": all_n, "pci": pci_n, "non_pci": all_n - pci_n, "report_shared": shared_n, "report_not_shared": all_n - shared_n},
            "tab_counts": tab_counts}


@router.get("/bookings/{booking_id}")
def booking_detail(booking_id: uuid.UUID, db: Session = Depends(get_db)):
    db.info["include_deleted"] = True            # an admin may open a deleted booking (to read it or restore it)
    b = db.get(Booking, booking_id)
    if b is None:
        raise not_found("Booking")
    history = db.scalars(select(BookingStatusHistory).where(BookingStatusHistory.booking_id == b.id)
                         .order_by(BookingStatusHistory.changed_at)).all()
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_({h.changed_by for h in history if h.changed_by}))).unique()}
    locks = db.scalars(select(BookingResourceLock).where(BookingResourceLock.booking_id == b.id)
                       .order_by(BookingResourceLock.created_at, BookingResourceLock.work_date)).all()
    audits = db.scalars(select(AuditLog).where(AuditLog.booking_id == b.id).order_by(AuditLog.created_at)).all()
    confs = db.scalars(select(BookingConflict).where(or_(BookingConflict.booking_id == b.id,
                                                         BookingConflict.conflicting_booking_id == b.id))
                       .order_by(BookingConflict.created_at.desc())).unique().all()
    crs = db.scalars(select(BookingChangeRequest).where(BookingChangeRequest.booking_id == b.id)
                     .order_by(BookingChangeRequest.created_at.desc())).unique().all()
    emails = db.scalars(select(EmailNotificationLog).where(EmailNotificationLog.booking_id == b.id)
                        .order_by(EmailNotificationLog.created_at.desc())).all()
    return {
        "booking": _out(db, b),
        "status_history": [{"from_status": h.from_status, "to_status": h.to_status, "reason": h.reason,
                            "changed_at": h.changed_at.isoformat(),
                            "changed_by": users[h.changed_by].email if h.changed_by in users else ("Spark" if "by Spark" in (h.reason or "") else "system")} for h in history],
        "locks": [{"work_date": lk.work_date.isoformat(), "lock_status": lk.lock_status, "is_forced": lk.is_forced,
                   "resource_id": str(lk.resource_id), "expires_at": lk.expires_at.isoformat() if lk.expires_at else None}
                  for lk in locks],
        "audit": [AuditOut.model_validate(a) for a in audits],
        "conflicts": [_conflict_out(c) for c in confs],
        "change_requests": [_cr_out(c) for c in crs],
        "emails": [{"id": str(e.id), "template_key": e.template_key, "recipient": e.recipient, "cc": e.cc, "status": e.status,
                    "attempts": e.attempts, "last_error": e.last_error, "created_at": e.created_at.isoformat()} for e in emails],
    }


@router.post("/availability/check")
def admin_check(body: AdminAvailabilityQuery, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    """Admin preview: like the requester check but includes conflicting booking IDs and inactive resources."""
    try:
        return booking_service.preview(db, admin, body.resource_id, body.activity_type_id, body.start_date,
                                       body.additional_days, exclude_booking_id=body.exclude_booking_id)
    except SchedulingError as e:
        raise bad_request(e.message, e.code)


@router.post("/availability/range")
def admin_range(body: AdminRangeQuery, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    """Working days an explicit start-end allocation would reserve (weekends, holidays and leave excluded)."""
    return booking_service.preview_range(db, body.resource_id, body.start_date, body.end_date, body.exclude_booking_id)


@router.post("/bookings", status_code=201)
def admin_create(body: AdminBookingCreate, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    data = body.model_dump(exclude={"initial_status", "duration_days", "end_date", "reason", "force", "additional_resource_ids", "additional_resources"})
    # Admin bookings need no approval: always created as confirmed (body.initial_status is ignored).
    b = booking_service.admin_create_booking(
        db, admin, booking_service.BookingInput(**data), initial_status="approved",
        duration_override=body.duration_days, end_date_override=body.end_date, force=_force(body.force), reason=body.reason,
        additional=[booking_service.ExtraAllocation(i) for i in body.additional_resource_ids]
        + [booking_service.ExtraAllocation(e.resource_id, e.start_date, e.working_days, e.end_date) for e in body.additional_resources])
    commit(db)
    return _out(db, b)


@router.put("/bookings/{booking_id}/report")
def set_booking_report(booking_id: uuid.UUID, body: ReportIn, db: Session = Depends(get_db),
                       admin: User = Depends(require_admin)):
    b = db.get(Booking, booking_id)
    if b is None:
        raise not_found("Booking")
    reports.set_report(db, b, admin, shared=body.report_shared, report_type=body.report_type,
                       comments=body.report_comments, url=body.report_url, notify_poc=body.notify_poc)
    commit(db)
    db.refresh(b)
    return _out(db, b)


@router.post("/bookings/{booking_id}/send-initiation-email")
def send_initiation_email(booking_id: uuid.UUID, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    """Send the Activity initiation email now (also usable to re-send). Approved bookings with a start date only."""
    b = booking_service.lock_booking(db, booking_id)
    if b.status != "approved" or not b.start_date:
        raise conflict("The initiation email can only be sent for approved bookings that have a start date.", "invalid_state")
    initiation.send(db, b, admin, manual=True)
    commit(db)
    return _out(db, b)


@router.post("/bookings/{booking_id}/approve")
def approve(booking_id: uuid.UUID, body: ApproveIn | None = None, db: Session = Depends(get_db),
            admin: User = Depends(require_admin)):
    b = booking_service.approve(db, admin, booking_id, _force(body.force if body else None),
                                suitable_to_scan=body.suitable_to_scan if body else None)
    commit(db)
    return _out(db, b)


@router.post("/bookings/{booking_id}/reject")
def reject(booking_id: uuid.UUID, body: RejectIn, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    b = booking_service.reject(db, admin, booking_id, body.reason)
    commit(db)
    return _out(db, b)


@router.post("/bookings/{booking_id}/delete")
def delete_booking(booking_id: uuid.UUID, body: CancelIn, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    """Soft delete (admin only): hidden everywhere, reservation freed, nothing erased, nobody emailed."""
    b = booking_service.delete_booking(db, admin, booking_id, body.reason)
    commit(db)
    db.info["include_deleted"] = True
    return _out(db, b)


@router.post("/bookings/{booking_id}/dismiss-pending")
def dismiss_pending(booking_id: uuid.UUID, body: DismissIn, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    """"No action needed": hide the booking from every pending-action list. The booking itself is unchanged."""
    b = booking_service.set_pending_dismissed(db, admin, booking_id, True, body.note)
    commit(db)
    return _out(db, b)


@router.post("/bookings/{booking_id}/undismiss-pending")
def undismiss_pending(booking_id: uuid.UUID, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    b = booking_service.set_pending_dismissed(db, admin, booking_id, False)
    commit(db)
    return _out(db, b)


@router.post("/bookings/{booking_id}/restore")
def restore_booking(booking_id: uuid.UUID, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    b = booking_service.restore_booking(db, admin, booking_id)
    commit(db)
    return _out(db, b)


@router.post("/bookings/{booking_id}/cancel")
def cancel(booking_id: uuid.UUID, body: CancelIn, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    b = booking_service.cancel(db, admin, booking_id, body.reason)
    commit(db)
    return _out(db, b)


@router.post("/bookings/{booking_id}/complete")
def complete(booking_id: uuid.UUID, body: CompleteIn | None = None, db: Session = Depends(get_db),
             admin: User = Depends(require_admin)):
    """Mark any approved booking as completed (bookings are no longer completed automatically)."""
    b = booking_service.mark_completed(db, admin, booking_id, body.note if body else None)
    commit(db)
    return _out(db, b)


@router.patch("/bookings/{booking_id}")
def modify(booking_id: uuid.UUID, body: BookingModify, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    changes = body.model_dump(exclude_unset=True, exclude={"reason", "force", "notify"})
    changes = {k: v for k, v in changes.items() if v is not None or k == "additional_comments"}
    b = booking_service.modify(db, admin, booking_id, changes, body.reason, _force(body.force), notify=body.notify)
    commit(db)
    return _out(db, b)


# =============================================================== change requests
@router.get("/change-requests")
def list_change_requests(status: str | None = "pending", db: Session = Depends(get_db)):
    q = select(BookingChangeRequest).order_by(BookingChangeRequest.created_at.desc())
    if status:
        q = q.where(BookingChangeRequest.status == status)
    return [_cr_out(c) for c in db.scalars(q.limit(500)).unique().all()]


@router.post("/change-requests/{cr_id}/decide")
def decide_change_request(cr_id: uuid.UUID, body: ChangeDecisionIn, db: Session = Depends(get_db),
                          admin: User = Depends(require_admin)):
    cr = booking_service.decide_change_request(db, admin, cr_id, body.approve, body.note, _force(body.force))
    commit(db)
    return _cr_out(cr)


# =============================================================== conflicts
def _conflict_out(c: BookingConflict) -> dict:
    return {
        "id": str(c.id), "booking_id": str(c.booking_id),
        "conflicting_booking_id": str(c.conflicting_booking_id) if c.conflicting_booking_id else None,
        "resource_id": str(c.resource_id) if c.resource_id else None,
        "resource_display_name": c.resource.display_name if c.resource else None,
        "engineer_name": c.resource.engineer_name if c.resource else None,
        "application_name": c.booking.application_name,
        "booking_status": c.booking.status,
        "booking_start_date": c.booking.start_date.isoformat(), "booking_end_date": c.booking.end_date.isoformat(),
        "conflicting_application_name": c.conflicting_booking.application_name if c.conflicting_booking else None,
        "conflicting_booking_status": c.conflicting_booking.status if c.conflicting_booking else None,
        "conflicting_start_date": c.conflicting_booking.start_date.isoformat() if c.conflicting_booking else None,
        "conflicting_end_date": c.conflicting_booking.end_date.isoformat() if c.conflicting_booking else None,
        "conflict_type": c.conflict_type, "description": c.description,
        "conflict_start_date": c.conflict_start_date.isoformat() if c.conflict_start_date else None,
        "conflict_end_date": c.conflict_end_date.isoformat() if c.conflict_end_date else None,
        "status": c.status, "resolution_note": c.resolution_note,
        "resolved_by": str(c.resolved_by) if c.resolved_by else None,
        "resolved_at": c.resolved_at.isoformat() if c.resolved_at else None,
        "created_at": c.created_at.isoformat(),
    }


@router.get("/conflicts")
def list_conflicts(status: str | None = "open", conflict_type: str | None = None, booking_id: uuid.UUID | None = None,
                   db: Session = Depends(get_db)):
    q = select(BookingConflict).order_by(BookingConflict.created_at.desc())
    if status:
        q = q.where(BookingConflict.status == status)
    if conflict_type:
        q = q.where(BookingConflict.conflict_type == conflict_type)
    if booking_id:
        q = q.where(or_(BookingConflict.booking_id == booking_id, BookingConflict.conflicting_booking_id == booking_id))
    rows = db.scalars(q.limit(1000)).unique().all()
    resolvers = {u.id: u.email for u in db.scalars(select(User).where(User.id.in_({c.resolved_by for c in rows if c.resolved_by}))).unique()}
    out = []
    for c in rows:
        d = _conflict_out(c)
        d["resolved_by_email"] = resolvers.get(c.resolved_by)
        out.append(d)
    return out


@router.post("/conflicts/{conflict_id}/resolve")
def resolve_conflict(conflict_id: uuid.UUID, body: ConflictResolveIn, db: Session = Depends(get_db),
                     admin: User = Depends(require_admin)):
    c = db.get(BookingConflict, conflict_id)
    if c is None:
        raise not_found("Conflict")
    if c.status != "open":
        raise bad_request("Conflict is already resolved.", "invalid_state")
    conflicts.resolve(db, c, admin, body.resolution_note.strip())
    commit(db)
    return _conflict_out(c)


# =============================================================== audit (read-only; no update/delete endpoints exist)
@router.get("/audit")
def audit_log(booking_id: uuid.UUID | None = None, actor: str | None = Query(None, max_length=254),
              action: str | None = Query(None, max_length=100), start: date | None = None, end: date | None = None,
              entity_type: str | None = None, limit: int = Query(200, le=1000), offset: int = 0,
              db: Session = Depends(get_db)):
    q = select(AuditLog)
    if booking_id:
        q = q.where(AuditLog.booking_id == booking_id)
    if actor:
        q = q.where(AuditLog.actor_email.ilike(f"%{actor}%"))
    if action:
        q = q.where(AuditLog.action.ilike(f"%{action}%"))
    if entity_type:
        q = q.where(AuditLog.entity_type == entity_type)
    if start:
        q = q.where(AuditLog.created_at >= datetime.combine(start, time.min))
    if end:
        q = q.where(AuditLog.created_at < datetime.combine(end + timedelta(days=1), time.min))
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.scalars(q.order_by(AuditLog.created_at.desc()).limit(limit).offset(offset)).all()
    return {"total": total, "items": [AuditOut.model_validate(a) for a in rows]}


@router.post("/jobs/run")
def run_jobs(db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    """Manually trigger the expiry sweeps (the worker also runs them periodically)."""
    expired = booking_service.expire_stale_pending(db)
    deactivated = booking_service.apply_scheduled_deactivations(db)
    commit(db)
    return {"expired": [str(x) for x in expired], "deactivated_resources": [str(x) for x in deactivated]}

