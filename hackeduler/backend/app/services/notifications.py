"""Email templates and the transactional outbox.

``enqueue_*`` functions only INSERT rows into ``email_notification_logs`` inside
the caller's transaction. Delivery happens later in the worker
(:mod:`app.services.email_sender`). Therefore:
  * a committed booking change always has its notification persisted, and
  * an SMTP failure can never roll back or corrupt a booking.

Templates use ``{{Variable Name}}`` placeholders. Substitution is a plain,
whitelist-based text replacement (no expression evaluation), and the output is
sent as text/plain, so template content cannot execute code or inject markup.
"""
from __future__ import annotations

import re
import uuid
from typing import Any, NamedTuple

from sqlalchemy.orm import Session

from ..emailutil import split_emails
from ..models import Booking, BookingStatus, EmailNotificationLog, EmailTemplate, User
from . import settings_service

PLACEHOLDER_RE = re.compile(r"\{\{\s*([A-Za-z][A-Za-z0-9 _/\-]*?)\s*\}\}")

ALLOWED_VARIABLES = {
    "Booking ID", "Application Name", "Application Version", "Activity Type", "PCI DSS Scope", "Yes/No",
    "Resource ID", "Resource Name", "Start Date", "End Date", "Duration", "POC Name", "POC Email", "Rejection Reason",
    "Booking Status", "Change Summary", "Reason", "Requester", "App URL", "Product", "Implementation",
    "User Name", "User Email", "Role", "Engineer Name", "Engineer Names", "Additional Comments", "Required Details", "Days Until Start", "Modified By",
    "Report Link", "Report Type", "Report Comments",
    "Message Subject", "Message", "Importance Tag",      # the message an administrator sends to POCs
}

SIGNATURE = "\n\nRegards,\nOffensive Security Team\n"

DEFAULT_TEMPLATES: dict[str, dict[str, str]] = {
    "admin_message_poc": {
        "name": "Admin message (to POC)",
        "subject": "[Hackeduler] {{Message Subject}}",
        "body": "{{Importance Tag}}\n\nHello {{POC Name}},\n\n{{Message}}" + SIGNATURE,
    },
    "booking_submitted_admin": {
        "name": "New booking request (to admins)",
        "subject": "[Hackeduler] New Booking Request – {{Booking ID}}",
        "body": (
            "Hello Admin,\n\nA new security assessment booking request has been submitted.\n\n"
            "- Booking ID: {{Booking ID}}\n- Application Name: {{Application Name}}\n"
            "- Application Version: {{Application Version}}\n- Activity Type: {{Activity Type}}\n"
            "- PCI DSS Scope: {{Yes/No}}\n- Resource: {{Resource ID}}\n- Start Date: {{Start Date}}\n"
            "- Expected End Date: {{End Date}}\n- POC Name: {{POC Name}}\n- POC Email: {{POC Email}}\n\n"
            "Please log in to the Hackeduler to review and approve or reject this request."
            + SIGNATURE
        ),
    },
    "booking_approved_poc": {
        "name": "Booking approved (to POC)",
        "subject": "[Hackeduler] Booking Approved – {{Booking ID}}",
        "body": (
            "Hello {{POC Name}},\n\nYour security assessment booking request has been approved.\n\n"
            "- Booking ID: {{Booking ID}}\n- Application Name: {{Application Name}}\n"
            "- Application Version: {{Application Version}}\n- Activity Type: {{Activity Type}}\n"
            "- Start Date: {{Start Date}}\n- Expected End Date: {{End Date}}\n- Booking Status: Approved\n\n"
            "Please coordinate with the Offensive Security team for further arrangements." + SIGNATURE
        ),
    },
    "booking_rejected_poc": {
        "name": "Booking rejected (to POC)",
        "subject": "[Hackeduler] Booking Rejected – {{Booking ID}}",
        "body": (
            "Hello {{POC Name}},\n\nYour security assessment booking request has been reviewed but could not be approved.\n\n"
            "- Booking ID: {{Booking ID}}\n- Application Name: {{Application Name}}\n"
            "- Activity Type: {{Activity Type}}\n- Requested Start Date: {{Start Date}}\n- Booking Status: Rejected\n\n"
            "Reason for rejection:\n\n{{Rejection Reason}}\n\n"
            "Please contact the Offensive Security team if you need further clarification." + SIGNATURE
        ),
    },
    "booking_modified_poc": {
        "name": "Booking modified (to POC)",
        "subject": "[Hackeduler] Booking Updated – {{Booking ID}}",
        "body": (
            "Hello {{POC Name}},\n\nYour security assessment booking has been updated by {{Modified By}}.\n\n"
            "- Booking ID: {{Booking ID}}\n- Application Name: {{Application Name}}\n"
            "- Application Version: {{Application Version}}\n- Activity Type: {{Activity Type}}\n"
            "- Resource: {{Resource ID}}\n- Security engineer(s): {{Engineer Names}}\n- Start Date: {{Start Date}}\n- Expected End Date: {{End Date}}\n"
            "- Booking Status: {{Booking Status}}\n\nWhat changed:\n{{Change Summary}}\n\nReason:\n{{Reason}}\n\n"
            "Please contact the Offensive Security team if you have any questions." + SIGNATURE
        ),
    },
    "booking_cancelled_poc": {
        "name": "Booking cancelled (to POC)",
        "subject": "[Hackeduler] Booking Cancelled – {{Booking ID}}",
        "body": (
            "Hello {{POC Name}},\n\nThe following security assessment booking has been cancelled.\n\n"
            "- Booking ID: {{Booking ID}}\n- Application Name: {{Application Name}}\n"
            "- Activity Type: {{Activity Type}}\n- Start Date: {{Start Date}}\n- Booking Status: Cancelled\n\n"
            "Reason:\n{{Reason}}" + SIGNATURE
        ),
    },
    "booking_impacted_poc": {
        "name": "Booking impacted by an administrative change (to POC)",
        "subject": "[Hackeduler] Schedule Review Required – {{Booking ID}}",
        "body": (
            "Hello {{POC Name}},\n\nAn administrative scheduling change affects your approved booking. "
            "Your booking has NOT been moved or cancelled; the Offensive Security team will review it and contact you "
            "if any change is required.\n\n- Booking ID: {{Booking ID}}\n- Application Name: {{Application Name}}\n"
            "- Activity Type: {{Activity Type}}\n- Start Date: {{Start Date}}\n- Expected End Date: {{End Date}}\n\n"
            "Details:\n{{Change Summary}}" + SIGNATURE
        ),
    },
    "change_request_admin": {
        "name": "Cancellation / reschedule request (to admins)",
        "subject": "[Hackeduler] Change Request – {{Booking ID}}",
        "body": (
            "Hello Admin,\n\nA requester has asked to change a booking.\n\n- Booking ID: {{Booking ID}}\n"
            "- Application Name: {{Application Name}}\n- Requester: {{Requester}}\n- Request: {{Change Summary}}\n"
            "- Reason: {{Reason}}\n\nPlease review the request in the Hackeduler." + SIGNATURE
        ),
    },
    "change_request_declined": {
        "name": "Cancellation / reschedule request declined (to requester/POC)",
        "subject": "[Hackeduler] Change Request Declined – {{Booking ID}}",
        "body": (
            "Hello {{POC Name}},\n\n{{Change Summary}}\n\n- Booking ID: {{Booking ID}}\n"
            "- Application Name: {{Application Name}}\n- Start Date: {{Start Date}}\n- Expected End Date: {{End Date}}\n"
            "- Booking Status: {{Booking Status}}\n\nReason:\n{{Reason}}" + SIGNATURE
        ),
    },
    "booking_expired_requester": {
        "name": "Pending request expired (to requester/POC)",
        "subject": "[Hackeduler] Booking Request Expired – {{Booking ID}}",
        "body": (
            "Hello {{POC Name}},\n\nThe booking request below was not reviewed within the reservation period and has "
            "expired. The reserved slot has been released. Please submit a new request if the assessment is still required.\n\n"
            "- Booking ID: {{Booking ID}}\n- Application Name: {{Application Name}}\n- Activity Type: {{Activity Type}}\n"
            "- Requested Start Date: {{Start Date}}" + SIGNATURE
        ),
    },
    "activity_initiation_poc": {
        "name": "Activity initiation - details needed before testing (to POC)",
        "subject": "[Hackeduler] Action needed before testing – {{Application Name}} ({{Start Date}})",
        "body": (
            "Hello {{POC Name}},\n\nYour security assessment starts {{Days Until Start}}. To start on time, please send "
            "us the details below before testing begins.\n\n"
            "- Booking ID: {{Booking ID}}\n- Application Name: {{Application Name}}\n"
            "- Application Version: {{Application Version}}\n- Activity Type: {{Activity Type}}\n"
            "- Security engineer(s): {{Engineer Names}}\n- Start Date: {{Start Date}}\n- Expected End Date: {{End Date}}\n\n"
            "What we need from you:\n\n{{Required Details}}\n\n"
            "Please reply to this email or contact the Offensive Security team. Never send passwords or secrets in "
            "plain email; we will agree a secure way to share them." + SIGNATURE
        ),
    },
    "report_shared_poc": {
        "name": "Penetration test report shared (to POC and requester)",
        "subject": "[Hackeduler] Penetration Test Report – {{Application Name}} | {{Booking ID}}",
        "format": "html",
        "body": (
            "<p>Hello {{POC Name}},</p><p>The {{Report Type}} for your security assessment has been shared by {{Modified By}}.</p>"
            "<table><tbody><tr><th>Booking ID</th><th>{{Booking ID}}</th></tr><tr><td>Application Name</td><td>{{Application Name}}</td></tr><tr><td>Application Version</td><td>{{Application Version}}</td></tr><tr><td>Activity Type</td><td>{{Activity Type}}</td></tr><tr><td>Report Type</td><td>{{Report Type}}</td></tr><tr><td>Report Link</td><td>{{Report Link}}</td></tr><tr><td>Report Comments</td><td>{{Report Comments}}</td></tr></tbody></table>"
            "<p>Please coordinate with the Offensive Security team if you have any questions.</p>"
            "<p>Regards,<br>Offensive Security Team</p>"
        ),
    },
    "user_welcome": {
        "name": "Welcome / account created (to new user)",
        "subject": "[Hackeduler] Your account is ready",
        "body": (
            "Hello {{User Name}},\n\nAn account has been created for you on Hackeduler, the Offensive Security "
            "scheduling portal.\n\n- Name: {{User Name}}\n- Email: {{User Email}}\n- Role: {{Role}}\n\n"
            "Sign in with your company single sign-on (SSO) account here:\n{{App URL}}\n\n"
            "Please contact the Offensive Security team if you have any trouble signing in." + SIGNATURE
        ),
    },
    "booking_confirmed_engineer": {
        "name": "Booking confirmed (to security engineer)",
        "subject": "[Hackeduler] Assignment Confirmed – {{Application Name}} ({{Start Date}})",
        "body": (
            "Hello {{Engineer Name}},\n\nYou have been assigned to the following confirmed security assessment.\n\n"
            "- Booking ID: {{Booking ID}}\n- Application Name: {{Application Name}}\n"
            "- Application Version: {{Application Version}}\n- Activity Type: {{Activity Type}}\n"
            "- PCI DSS Scope: {{Yes/No}}\n- Start Date: {{Start Date}}\n- Expected End Date: {{End Date}}\n"
            "- POC Name: {{POC Name}}\n- POC Email: {{POC Email}}\n\nAdditional comments:\n{{Additional Comments}}\n\n"
            "Details are available in Hackeduler: {{App URL}}" + SIGNATURE
        ),
    },
}


def template_variables(text: str) -> set[str]:
    return {m.group(1) for m in PLACEHOLDER_RE.finditer(text)}


def validate_template(subject: str, body: str) -> None:
    unknown = (template_variables(subject) | template_variables(body)) - ALLOWED_VARIABLES
    if unknown:
        raise ValueError(f"Unknown template variable(s): {', '.join(sorted(unknown))}")
    if "\n" in subject or "\r" in subject:
        raise ValueError("Subject must be a single line")


def render(text: str, ctx: dict[str, Any]) -> str:
    return PLACEHOLDER_RE.sub(lambda m: str(ctx.get(m.group(1), "")), text)


def engineer_names(b: Booking) -> str:
    """Names of every security engineer on the booking (primary first), comma-separated; one resource per person."""
    names = [r.engineer_name or r.display_name for r in engineer_resources(b)]
    return ", ".join(dict.fromkeys(names)) or "Not required"


def booking_context(b: Booking, **extra: Any) -> dict[str, Any]:
    from ..config import get_settings

    yes_no = "Yes" if b.pci_dss_scope else "No"
    ctx = {
        "Booking ID": str(b.id),
        "Application Name": b.application_name,
        "Application Version": b.application_version,
        "Activity Type": b.activity_name_snapshot,
        "PCI DSS Scope": yes_no,
        "Yes/No": yes_no,
        "Resource ID": b.resource.display_name if b.resource else "Not required",
        "Resource Name": b.resource.display_name if b.resource else "Not required",
        "Engineer Names": engineer_names(b),
        "Start Date": b.start_date.isoformat() if b.start_date else "To be scheduled",
        "End Date": b.end_date.isoformat() if b.end_date else "To be scheduled",
        "Duration": f"{b.duration_days} working days" if b.duration_days else "Not applicable",
        "Product": b.product.name if b.product else "",
        "Implementation": b.implementation.name if b.implementation else "",
        "POC Name": b.poc_name,
        "POC Email": b.poc_email,
        "Rejection Reason": b.rejection_reason or "",
        "Booking Status": BookingStatus.LABELS.get(b.status, b.status),
        "Requester": b.requester.full_name if b.requester else "",
        "App URL": get_settings().app_base_url,
        "Change Summary": "",
        "Reason": "",
        "Modified By": "",
        "Report Link": b.report_url or "",
        "Report Type": {"V1": "Not Met Report", "Met": "Met Report"}.get(b.report_type or "", b.report_type or ""),
        "Report Comments": b.report_comments or "None",
    }
    ctx.update(extra)
    return ctx


class Tpl(NamedTuple):
    subject: str
    body: str
    fmt: str = "text"
    layout: str = "classic"
    accent: str = "#0f2744"


def _get_template(db: Session, key: str) -> Tpl | None:
    t = db.query(EmailTemplate).filter_by(key=key).one_or_none()
    if t is not None:
        if not t.is_active:
            return None
        return Tpl(t.subject_template, t.body_template, t.body_format or "text", t.layout or "classic", t.accent or "#0f2744")
    d = DEFAULT_TEMPLATES[key]
    return Tpl(d["subject"], d["body"], d.get("format", "text"))


def _bodies(tpl: Tpl, ctx: dict[str, Any], subject: str) -> tuple[str, str]:
    """(plain text, complete HTML document with logo header and footer). See services/email_html.py."""
    from . import email_html
    return email_html.build(tpl.body, tpl.fmt, ctx, subject, layout=tpl.layout, accent=tpl.accent)


def enqueue(db: Session, key: str, recipients: list[str], ctx: dict[str, Any], booking_id: uuid.UUID | None = None) -> list[EmailNotificationLog]:
    tpl = _get_template(db, key)
    if tpl is None:
        return []
    subject = render(tpl[0], ctx).replace("\r", " ").replace("\n", " ")[:300]
    body, body_html = _bodies(tpl, ctx, subject)
    rows = []
    seen = set()
    for r in recipients:
        r = (r or "").strip()
        if not r or r.lower() in seen:
            continue
        seen.add(r.lower())
        row = EmailNotificationLog(id=uuid.uuid4(), template_key=key, booking_id=booking_id, recipient=r, subject=subject, body=body, body_html=body_html)
        db.add(row)
        rows.append(row)
    return rows


def enqueue_combined(db: Session, key: str, to: list[str], cc: list[str], ctx: dict[str, Any],
                     booking_id: uuid.UUID | None = None, importance: str | None = None) -> EmailNotificationLog | None:
    """ONE email addressed To everyone in ``to`` with ``cc`` copied - the same message, not a copy per person.
    Addresses are de-duplicated; anyone in To is dropped from Cc."""
    tpl = _get_template(db, key)
    if tpl is None:
        return None
    to_l = list(dict.fromkeys(a.strip() for a in to if a and a.strip()))
    seen = {a.lower() for a in to_l}
    cc_l = []
    for a in cc:
        a = (a or "").strip()
        if a and a.lower() not in seen:
            seen.add(a.lower())
            cc_l.append(a)
    if not to_l:
        return None
    subject = render(tpl[0], ctx).replace("\r", " ").replace("\n", " ")[:300]
    row = EmailNotificationLog(id=uuid.uuid4(), template_key=key, booking_id=booking_id, recipient=", ".join(to_l),
                               cc=", ".join(cc_l) or None, subject=subject, importance=importance, **dict(zip(("body", "body_html"), _bodies(tpl, ctx, subject))))
    db.add(row)
    return row


def enqueue_poc(db: Session, key: str, recipients: list[str], ctx: dict[str, Any],
                booking_id: uuid.UUID | None = None, cc: list[str] | None = None) -> list[EmailNotificationLog]:
    """An email to the POCs: ONE message addressed To all of them (not one email per POC); ``cc`` is copied on it."""
    row = enqueue_combined(db, key, recipients, cc or [], ctx, booking_id)
    return [row] if row else []


def engineer_emails(b: Booking) -> list[str]:
    """Email addresses of every assigned security engineer (primary first); engineers without an email are skipped."""
    return [r.engineer_email for r in engineer_resources(b) if r.engineer_email]


def admin_recipients(db: Session) -> list[str]:
    return list(settings_service.get_setting(db, "admin_notification_recipients") or [])


def enqueue_admins(db: Session, key: str, ctx: dict[str, Any], booking_id: uuid.UUID | None = None) -> list[EmailNotificationLog]:
    """An email to the admins: ONE message addressed To all admin notification recipients (not one email per admin)."""
    row = enqueue_combined(db, key, admin_recipients(db), [], ctx, booking_id)
    return [row] if row else []


def poc_recipients(db: Session, b: Booking) -> list[str]:
    rec = split_emails(b.poc_email)
    if settings_service.get_setting(db, "notify_requester_copy") and b.requester and b.source == "requester":
        rec.append(b.requester.email)
    return rec


IMPORTANCE_TAGS = {"medium": ("Importance: Medium", "#fef3c7", "#92400e"), "high": ("Importance: High", "#fee2e2", "#991b1b")}


def send_admin_message(db: Session, b: Booking, subject: str, message: str, importance: str, sender: str) -> EmailNotificationLog | None:
    """An administrator's own message to the booking's POC(s): ONE email (To = the POC(s), Cc = the admin notification
    recipients), in the same branded layout as every other email. Placeholders in the subject / message are filled in
    for this booking. Returns None when the booking has no POC address."""
    to = split_emails(b.poc_email)
    if not to:
        return None
    base = booking_context(b)
    ctx = {**base, "Message Subject": render(subject, base).replace("\r", " ").replace("\n", " ").strip()[:200],
           "Message": render(message, base).strip(), "Modified By": sender}
    tag = IMPORTANCE_TAGS.get(importance)
    ctx["Importance Tag"] = tag[0] if tag else ""
    if tag:
        ctx["_html"] = {"Importance Tag": f'<p style="margin:0 0 14px;"><span style="display:inline-block;border-radius:4px;padding:2px 10px;font-size:12px;font-weight:700;background:{tag[1]};color:{tag[2]};">{tag[0]}</span></p>'}
    return enqueue_combined(db, "admin_message_poc", to, admin_recipients(db), ctx, b.id, importance=importance if importance != "low" else "low")


def notify_submitted(db: Session, b: Booking) -> None:
    enqueue_admins(db, "booking_submitted_admin", booking_context(b), b.id)


def engineer_resources(b: Booking) -> list:
    """Every security resource working on the booking (primary first)."""
    out = [b.resource] if b.resource else []
    out += [r for r in getattr(b, "extra_resources", []) if r not in out]
    return out


def notify_engineers(db: Session, b: Booking) -> None:
    """Tell the assigned security engineer(s) a booking is confirmed: ONE email addressed To all of them (not one each).
    Engineers without an email address are skipped."""
    engineers = [r for r in engineer_resources(b) if r.engineer_email]
    if not engineers:
        return
    names = ", ".join(dict.fromkeys(r.engineer_name or r.display_name for r in engineers))
    ctx = booking_context(b, **{"Engineer Name": names, "Additional Comments": b.additional_comments or "None"})
    enqueue_combined(db, "booking_confirmed_engineer", [r.engineer_email for r in engineers], [], ctx, b.id)


def notify_approved(db: Session, b: Booking) -> None:
    enqueue_poc(db, "booking_approved_poc", poc_recipients(db, b), booking_context(b), b.id)
    notify_engineers(db, b)
    from . import initiation

    initiation.send_if_due(db, b)  # approved inside the initiation window => goes out right away


def notify_user_welcome(db: Session, user) -> None:
    from .sso import public_base_url

    ctx = {"User Name": user.full_name, "User Email": user.email, "Role": "Administrator" if user.is_admin else "Requester",
           "App URL": public_base_url(db)}
    enqueue(db, "user_welcome", [user.email], ctx)


def notify_rejected(db: Session, b: Booking) -> None:
    enqueue_poc(db, "booking_rejected_poc", poc_recipients(db, b), booking_context(b), b.id)


def notify_modified(db: Session, b: Booking, summary: str, reason: str, previous_engineers: list[str] | None = None,
                    modified_by: str = "") -> None:
    """ONE email: To the POCs, with the assigned engineer(s) in Cc - and the previous engineer(s) too when the resource changed -
    and the requester, who gets a copy. ``modified_by`` is the name of the person who made the change."""
    # The requester gets a copy too (when they are not already in To through the "requester copy" setting). Bookings an
    # admin created themselves have no separate requester: that account is the admin, so nobody extra is copied.
    requester = [b.requester.email] if b.requester and b.requester.email and b.source == "requester" else []
    cc = engineer_emails(b) + list(previous_engineers or []) + requester
    enqueue_poc(db, "booking_modified_poc", poc_recipients(db, b),
                booking_context(b, **{"Change Summary": summary, "Reason": reason, "Modified By": modified_by}), b.id, cc=cc)


def notify_report_shared(db: Session, b: Booking, modified_by: str = "") -> None:
    """ONE email: To the POC(s) and the requester, Cc the Admin notification recipients and the assigned engineer(s)."""
    requester = [b.requester.email] if b.requester and b.requester.email and b.source == "requester" else []
    to = poc_recipients(db, b) + requester
    cc = admin_recipients(db) + engineer_emails(b)
    enqueue_combined(db, "report_shared_poc", to, cc, booking_context(b, **{"Modified By": modified_by}), b.id)


def notify_cancelled(db: Session, b: Booking, reason: str) -> None:
    enqueue_poc(db, "booking_cancelled_poc", poc_recipients(db, b), booking_context(b, Reason=reason), b.id)


def notify_impacted(db: Session, b: Booking, summary: str) -> None:
    enqueue_poc(db, "booking_impacted_poc", poc_recipients(db, b), booking_context(b, **{"Change Summary": summary}), b.id)


def notify_change_request(db: Session, b: Booking, summary: str, reason: str, actor: User | None = None) -> None:
    """To admins. "Requester" is the person who sent this request (the booking's requester or a POC), not the owner."""
    extra: dict[str, Any] = {"Change Summary": summary, "Reason": reason}
    if actor is not None:
        extra["Requester"] = actor.full_name
    enqueue_admins(db, "change_request_admin", booking_context(b, **extra), b.id)


def notify_expired(db: Session, b: Booking) -> None:
    enqueue_poc(db, "booking_expired_requester", poc_recipients(db, b), booking_context(b), b.id)
