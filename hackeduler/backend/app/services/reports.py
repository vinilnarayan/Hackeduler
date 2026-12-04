"""Report-sharing on a booking: shared yes/no, which report (V1 or Met) and free-text comments.

Used by the assigned engineer (resource role) and by admins. Nothing else on the booking changes.
"""
from __future__ import annotations

from urllib.parse import urlparse

import uuid

from sqlalchemy.orm import Session

from ..errors import bad_request, conflict, not_found
from ..models import Booking, BookingReport, BookingStatus, SparkIntegration, User
from . import audit
from .availability import now_utc

REPORT_TYPES = ("V1", "Met")
# Stored values stay V1 / Met (no data change); people see these names.
REPORT_LABELS = {"V1": "Not Met Report", "Met": "Met Report"}
REPORTABLE = (BookingStatus.APPROVED, BookingStatus.COMPLETED)


def clean_url(value: str | None) -> str | None:
    """Report link: optional, but when given it must be an absolute https URL (no spaces, <= 2000 chars)."""
    v = (value or "").strip()
    if not v:
        return None
    parsed = urlparse(v)
    if parsed.scheme.lower() != "https" or not parsed.netloc or any(c.isspace() for c in v) or len(v) > 2000:
        raise bad_request("The report link must be a valid https:// URL (for example your SharePoint link).")
    return v


def set_report(db: Session, b: Booking, actor: User, *, shared: bool, report_type: str | None,
               comments: str | None, url: str | None = None, notify_poc: bool = False) -> Booking:
    if b.status not in REPORTABLE:
        raise bad_request("Report details can only be recorded on approved or completed bookings.")
    if report_type is not None and report_type not in REPORT_TYPES:
        raise bad_request("Report type must be Not Met Report or Met Report.")
    if shared and not report_type:
        raise bad_request("Choose the report type (Not Met Report or Met Report) when marking the report as shared.")
    comments = (comments or "").strip() or None
    url = clean_url(url)
    if shared and not url:
        raise bad_request("Enter the SharePoint link to the report when marking it as shared.")
    prev = {"report_shared": b.report_shared, "report_type": b.report_type, "report_comments": b.report_comments,
            "report_url": b.report_url}
    if shared and not b.report_shared:
        b.report_shared_at = now_utc()
    elif not shared:
        b.report_shared_at = None
    b.report_shared, b.report_type, b.report_comments, b.report_url = shared, report_type, comments, url
    b.report_updated_by = actor.id
    if shared and report_type and url and (report_type, url) != (prev["report_type"], prev["report_url"]):
        db.add(BookingReport(id=uuid.uuid4(), booking_id=b.id, report_type=report_type, report_url=url, comments=comments,
                             source="manual", created_by=actor.id, received_at=now_utc()))
    db.flush()
    audit.record(db, "booking.report_updated", actor, entity_type="booking", entity_id=b.id, booking_id=b.id,
                 previous=prev, new={"report_shared": shared, "report_type": report_type, "report_comments": comments, "report_url": url,
                          "poc_notified": bool(shared and notify_poc)})
    if shared and notify_poc:
        from . import notifications

        notifications.notify_report_shared(db, b, actor.full_name)
    return b


# ----------------------------------------------------------------------------------------------- Spark feed
SPARK_NAMES = {"met report": "Met", "not met report": "V1"}


def host_allowed(url: str, hosts: list[str]) -> bool:
    """The link's host must equal, or be a sub-domain of, one of the allowed hosts (empty list = any https host)."""
    if not hosts:
        return True
    host = (urlparse(url).hostname or "").lower()
    return any(host == h.lower().lstrip("*.") or host.endswith("." + h.lower().lstrip("*.")) for h in hosts)


def receive_from_spark(db: Session, cfg: SparkIntegration, *, booking_id: uuid.UUID, report_name: str,
                       report_url: str, comments: str | None) -> tuple[str, Booking]:
    """Record a report sent by Spark. Returns ("saved" | "duplicate", booking).

    A call whose type and link equal the booking's current report is a retry: nothing changes and nobody is emailed.
    Any other call is a new report: it becomes the current one and the earlier reports stay in the history.
    """
    rtype = SPARK_NAMES.get((report_name or "").strip().lower())
    if rtype is None:
        raise bad_request('report_name must be "Met Report" or "Not Met Report".', "invalid_report_name")
    url = clean_url(report_url)
    if not url:
        raise bad_request("report_url is required.", "invalid_report_url")
    if not host_allowed(url, list(cfg.allowed_hosts or [])):
        raise bad_request("report_url is not on an allowed address.", "report_url_not_allowed")
    b = db.get(Booking, booking_id, with_for_update={"of": Booking})
    if b is None:
        raise not_found("Booking")
    if b.status not in REPORTABLE:
        raise conflict("Reports can only be recorded on approved or completed bookings.", "booking_not_reportable")
    if b.report_shared and (b.report_type, b.report_url) == (rtype, url):
        return "duplicate", b
    comments = (comments or "").strip()[:2000] or None
    prev = {"report_shared": b.report_shared, "report_type": b.report_type, "report_comments": b.report_comments,
            "report_url": b.report_url}
    now = now_utc()
    b.report_shared, b.report_type, b.report_comments, b.report_url = True, rtype, comments, url
    b.report_shared_at, b.report_updated_by = now, None
    db.add(BookingReport(id=uuid.uuid4(), booking_id=b.id, report_type=rtype, report_url=url, comments=comments,
                         source="spark", created_by=None, received_at=now))
    db.flush()
    audit.record(db, "booking.report_updated", None, entity_type="booking", entity_id=b.id, booking_id=b.id, previous=prev,
                 new={"report_shared": True, "report_type": rtype, "report_comments": comments, "report_url": url,
                      "source": "spark", "poc_notified": True})
    from . import notifications

    notifications.notify_report_shared(db, b, "Spark")
    return "saved", b
