"""Admin: what every engineer still has to do (the work the engineers are reminded about after signing in)."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import require_admin
from ..models import Booking, BookingStatus, SecurityResource
from ..services import settings_service

router = APIRouter(prefix="/api/admin/pending-actions", tags=["admin"], dependencies=[Depends(require_admin)])


@router.get("")
def pending_actions(db: Session = Depends(get_db)) -> dict:
    return build(db)


def build(db: Session, only_resource_id=None) -> dict:
    """Per active engineer: bookings to mark complete (approved, end date passed) and reports to share
    (completed, no report shared yet). A booking with several engineers appears under each of them."""
    today = settings_service.org_today(db)
    rows = db.scalars(
        select(Booking).where(
            Booking.pending_dismissed_at.is_(None),
            ((Booking.status == BookingStatus.APPROVED) & ((Booking.end_date < today) | Booking.concluded_at.is_not(None)))
            | ((Booking.status == BookingStatus.COMPLETED) & (Booking.report_shared.is_not(True)))
        ).order_by(Booking.end_date, Booking.created_at)
    ).unique().all()
    resources = {r.id: r for r in db.scalars(select(SecurityResource).where(SecurityResource.is_active.is_(True))).all()
                 if only_resource_id is None or r.id == only_resource_id}
    by_engineer: dict = {rid: [] for rid in resources}
    for b in rows:
        kind = "complete" if b.status == BookingStatus.APPROVED else "report"
        days = (today - b.end_date).days if b.end_date else None
        item = {
            "kind": kind, "booking_id": str(b.id), "application_name": b.application_name,
            "application_version": b.application_version, "activity_name": b.activity_type.name if b.activity_type else None,
            "start_date": b.start_date, "end_date": b.end_date, "days_since_end": days, "status": b.status,
            "concluded": b.concluded_at is not None, "concluded_note": b.concluded_note,
        }
        for r in ([b.resource] if b.resource else []) + list(b.extra_resources):
            if r.id in by_engineer:
                by_engineer[r.id].append(item)
    engineers = [
        {"resource_id": str(rid), "code": resources[rid].code, "name": resources[rid].engineer_name or resources[rid].display_name,
         "items": items}
        for rid, items in sorted(by_engineer.items(), key=lambda kv: resources[kv[0]].sequence_no) if items
    ]
    flat = [i for e in engineers for i in e["items"]]
    return {
        "as_of": today,
        "counts": {"total": len(flat), "complete": sum(i["kind"] == "complete" for i in flat),
                   "report": sum(i["kind"] == "report" for i in flat),
                   "engineers_with_items": len(engineers), "engineers_without_items": len(resources) - len(engineers)},
        "engineers": engineers,
    }
