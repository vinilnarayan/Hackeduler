"""Request/response schemas.

Requester-facing input models use ``extra='forbid'``: fields such as end_date,
duration_days, status or force are REJECTED rather than silently ignored, so a
requester cannot even attempt to supply backend-calculated or admin-only values.
Requester-facing output models never contain engineer identities.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal

import re
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator, model_validator

from .emailutil import email_in_list, normalize_poc_emails
from .models import BookingStatus


_EMAIL_RE = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$")


def _validate_email(v: str) -> str:
    v = v.strip()
    if len(v) > 254 or not _EMAIL_RE.match(v):
        raise ValueError("value is not a valid email address")
    return v


# Accepts internal domains such as *.local that strict validators reject; still rejects malformed / header-injection input.
EmailStr = Annotated[str, AfterValidator(_validate_email)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------- auth / users
class LoginIn(Strict):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class ProductRef(BaseModel):
    id: uuid.UUID
    name: str


class UserOut(ORM):
    id: uuid.UUID
    email: str
    full_name: str
    role: str
    is_active: bool
    last_login_at: datetime | None = None
    has_password: bool = True
    sso_provider_id: uuid.UUID | None = None
    sso_provider_name: str | None = None
    last_login_method: str | None = None
    deleted_at: datetime | None = None
    product_id: uuid.UUID | None = None
    product_name: str | None = None
    implementation_id: uuid.UUID | None = None
    implementation_name: str | None = None
    # every product the person belongs to (primary first) and the additional ones' ids
    products: list[ProductRef] = Field(default_factory=list)
    extra_product_ids: list[uuid.UUID] = Field(default_factory=list)
    resource_id: uuid.UUID | None = None
    resource_name: str | None = None
    is_lead: bool = False
    ui_style: str | None = None      # personal choice; null = organisation default
    ui_mode: str | None = None


class UserCreate(Strict):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=200)
    password: str | None = Field(default=None, min_length=12, max_length=256,
                                 description="Omit to create an SSO-only account (pre-provisioning)")
    role: Literal["admin", "requester", "resource"]
    product_id: uuid.UUID | None = None
    implementation_id: uuid.UUID | None = None
    extra_product_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50, description="Additional products (needs a primary product)")
    resource_id: uuid.UUID | None = Field(default=None, description="Required for the resource role: the security resource this person is")
    is_lead: bool = Field(default=False, description="Resource role only: a team lead can also open the Team Calendar")


class UserUpdate(Strict):
    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    role: Literal["admin", "requester", "resource"] | None = None
    resource_id: uuid.UUID | None = Field(default=None, description="Resource this user represents (resource role)")
    is_lead: bool | None = None
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=12, max_length=256)
    remove_password: bool | None = None
    unlink_sso: bool | None = None
    product_id: uuid.UUID | None = Field(default=None, description="null clears the product (and implementation)")
    implementation_id: uuid.UUID | None = None
    extra_product_ids: list[uuid.UUID] | None = Field(default=None, max_length=50, description="Replaces the additional products; [] clears them")


class PasswordChange(Strict):
    current_password: str = Field(max_length=256)
    new_password: str = Field(min_length=12, max_length=256)


# ---------------------------------------------------------------- resources
class ResourcePublic(ORM):
    """Anonymous view for requesters - NO engineer identity."""
    id: uuid.UUID
    code: str
    display_name: str
    is_active: bool


class ResourceAdmin(ORM):
    id: uuid.UUID
    sequence_no: int
    code: str
    display_name: str
    engineer_name: str
    engineer_email: str | None
    notes: str | None
    is_active: bool
    visible_to_requesters: bool = True
    deactivated_at: datetime | None
    inactive_from: date | None = None
    inactive_reason: str | None = None
    deleted_at: datetime | None = None
    created_at: datetime


class ResourceCreate(Strict):
    engineer_name: str = Field(min_length=1, max_length=200)
    engineer_email: EmailStr | None = None
    notes: str | None = Field(default=None, max_length=2000)
    visible_to_requesters: bool = True


class ResourceUpdate(Strict):
    engineer_name: str | None = Field(default=None, min_length=1, max_length=200)
    engineer_email: EmailStr | None = None
    notes: str | None = Field(default=None, max_length=2000)
    visible_to_requesters: bool | None = None
    is_active: bool | None = Field(default=None, description="false = deactivate immediately (today); true = reactivate")
    inactive_from: date | None = Field(default=None, description="Deactivate from this date (today or later); null cancels a scheduled deactivation")
    reason: str | None = Field(default=None, max_length=2000)


# ---------------------------------------------------------------- activity types
class ActivityOut(ORM):
    id: uuid.UUID
    name: str
    description: str | None
    base_duration_days: int | None
    requires_resource: bool = True
    allow_additional_days: bool
    max_additional_days: int
    is_active: bool
    sort_order: int
    visible_to_requesters: bool = True
    deleted_at: datetime | None = None
    yearly_limit: int | None = None
    quota: dict | None = None      # {year, limit, used, remaining}; only filled for requesters


class ActivityAdminOut(ActivityOut):
    initiation_email_enabled: bool = True
    initiation_days_before: int | None = None
    initiation_details: str | None = None
    initiation_details_default: str | None = None   # the built-in checklist used when initiation_details is empty


class ActivityCreate(Strict):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    base_duration_days: int | None = Field(default=None, gt=0, le=250, strict=True,
                                           description="Required when the activity needs a security resource")
    requires_resource: bool = True
    allow_additional_days: bool = False
    max_additional_days: int = Field(default=0, ge=0, le=250, strict=True)
    sort_order: int = 0
    visible_to_requesters: bool = True
    yearly_limit: int | None = Field(default=None, ge=1, le=100000, strict=True)
    initiation_email_enabled: bool = True
    initiation_days_before: int | None = Field(default=None, ge=0, le=365, strict=True)
    initiation_details: str | None = Field(default=None, max_length=20000)


class ActivityUpdate(Strict):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    base_duration_days: int | None = Field(default=None, gt=0, le=250, strict=True)
    requires_resource: bool | None = None
    allow_additional_days: bool | None = None
    max_additional_days: int | None = Field(default=None, ge=0, le=250, strict=True)
    is_active: bool | None = None
    sort_order: int | None = None
    visible_to_requesters: bool | None = None
    yearly_limit: int | None = Field(default=None, ge=1, le=100000, strict=True)
    initiation_email_enabled: bool | None = None
    initiation_days_before: int | None = Field(default=None, ge=0, le=365, strict=True)
    initiation_details: str | None = Field(default=None, max_length=20000)


# ---------------------------------------------------------------- holidays / leave
class HolidayOut(ORM):
    id: uuid.UUID
    name: str
    holiday_date: date
    description: str | None


class HolidayIn(Strict):
    name: str = Field(min_length=1, max_length=200)
    holiday_date: date
    description: str | None = Field(default=None, max_length=2000)


class HolidayUpdate(Strict):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    holiday_date: date | None = None
    description: str | None = Field(default=None, max_length=2000)


class LeaveOut(ORM):
    id: uuid.UUID
    resource_id: uuid.UUID
    resource_code: str
    resource_display_name: str
    engineer_name: str
    start_date: date
    end_date: date
    leave_type: str | None
    reason: str | None
    status: str


class LeaveIn(Strict):
    resource_id: uuid.UUID
    start_date: date
    end_date: date
    leave_type: str | None = Field(default=None, max_length=100)
    reason: str | None = Field(default=None, max_length=2000)


class LeaveUpdate(Strict):
    start_date: date | None = None
    end_date: date | None = None
    leave_type: str | None = Field(default=None, max_length=100)
    reason: str | None = Field(default=None, max_length=2000)


class ReportIn(Strict):
    report_shared: bool
    report_type: Literal["V1", "Met"] | None = None
    report_comments: str | None = Field(default=None, max_length=5000)
    report_url: str | None = Field(default=None, max_length=2000)
    notify_poc: bool = False   # tell the POC, requester (Cc admins + engineers) that the report is shared


# ---------------------------------------------------------------- bookings
class AvailabilityQuery(Strict):
    resource_id: uuid.UUID
    activity_type_id: uuid.UUID
    start_date: date
    additional_days: int = Field(default=0, ge=0, le=250)


class AdminAvailabilityQuery(AvailabilityQuery):
    exclude_booking_id: uuid.UUID | None = None


class AdminRangeQuery(Strict):
    """Preview of an explicit start-end allocation (the admin typed an end date)."""
    resource_id: uuid.UUID | None = None
    start_date: date
    end_date: date
    exclude_booking_id: uuid.UUID | None = None


class AutoAvailabilityQuery(Strict):
    """Requester preview without choosing a resource; the system assigns one."""
    activity_type_id: uuid.UUID
    start_date: date | None = None
    additional_days: int = Field(default=0, ge=0, le=250)


class BookingCreate(Strict):
    """Requester submission. NO end_date / duration / status / force fields - those are backend-controlled."""
    application_name: str = Field(min_length=1, max_length=255)
    application_version: str = Field(min_length=1, max_length=100)
    activity_type_id: uuid.UUID
    pci_dss_scope: bool
    resource_id: uuid.UUID | None = Field(default=None, description="Optional preferred resource; omit to assign automatically")
    start_date: date | None = Field(default=None, description="Required unless the activity needs no security resource")
    poc_name: str = Field(min_length=1, max_length=255)
    poc_email: Annotated[str, Field(max_length=2000), AfterValidator(normalize_poc_emails)] = Field(
        description="One or more email addresses, separated by commas (max 10)")
    additional_comments: str | None = Field(default=None, max_length=4000)
    additional_days: int = Field(default=0, ge=0, le=250)
    product_id: uuid.UUID | None = Field(default=None, description="One of your products; omit for your primary product")
    implementation_id: uuid.UUID | None = None


class ForceIn(Strict):
    confirm: bool
    reason: str = Field(min_length=1, max_length=2000)


class ExtraResourceIn(Strict):
    """An additional resource on an admin booking. Leave the dates empty to reserve the same dates as the main
    resource, or give it its own slice of the activity: a start date plus working days (or an end date)."""
    resource_id: uuid.UUID
    start_date: date | None = None
    working_days: int | None = Field(default=None, gt=0, le=250, strict=True)
    end_date: date | None = None

    @model_validator(mode="after")
    def _one_length(self):
        if self.working_days is not None and self.end_date is not None:
            raise ValueError("Give either working_days or end_date for an additional resource, not both.")
        return self


class AdminBookingCreate(BookingCreate):
    # Admin bookings are always confirmed; the field is accepted for older clients but pending is no longer honoured.
    initial_status: Literal["approved", "pending_approval"] = "approved"
    additional_resource_ids: list[uuid.UUID] = Field(default_factory=list, max_length=10,
                                                      description="Extra resources blocked for the same dates")
    additional_resources: list[ExtraResourceIn] = Field(default_factory=list, max_length=10,
                                                        description="Extra resources, each optionally with its own start date and length")
    duration_days: int | None = Field(default=None, gt=0, le=250)
    end_date: date | None = None
    reason: str | None = Field(default=None, max_length=2000)
    force: ForceIn | None = None
    product_id: uuid.UUID | None = None
    suitable_to_scan: bool = False          # an admin booking is approved straight away, so the decision is made here


class SendEmailIn(BaseModel):
    """An administrator's message to the POCs of the selected bookings (one email per booking)."""
    booking_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)
    subject: str = Field(min_length=1, max_length=200)
    message: str = Field(min_length=1, max_length=5000)
    importance: Literal["low", "medium", "high"] = "low"

    @field_validator("subject", "message")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("must not be blank")
        return v


class BookingModify(Strict):
    resource_id: uuid.UUID | None = None
    start_date: date | None = None
    activity_type_id: uuid.UUID | None = None
    additional_days: int | None = Field(default=None, ge=0, le=250)
    duration_days: int | None = Field(default=None, gt=0, le=250)
    end_date: date | None = None
    recalculate: bool | None = None
    application_name: str | None = Field(default=None, min_length=1, max_length=255)
    application_version: str | None = Field(default=None, min_length=1, max_length=100)
    pci_dss_scope: bool | None = None
    suitable_to_scan: bool | None = None    # admin only
    poc_name: str | None = Field(default=None, min_length=1, max_length=255)
    poc_email: Annotated[str, Field(max_length=2000), AfterValidator(normalize_poc_emails)] | None = None
    additional_comments: str | None = Field(default=None, max_length=4000)
    product_id: uuid.UUID | None = None
    implementation_id: uuid.UUID | None = None
    # The FULL list of additional resources wanted on the booking (admin "Also block other resources"); omit to keep
    # the current ones, [] to release them all.
    additional_resources: list[ExtraResourceIn] | None = Field(default=None, max_length=10)
    reason: str = Field(min_length=1, max_length=2000)
    force: ForceIn | None = None
    notify: bool = True      # admin: False = save without emailing the POC / requester (the choice is audited)


class ResourceBookingEdit(Strict):
    """What the assigned security engineer may change on their own booking: details only, with a required reason."""
    application_name: str | None = Field(default=None, min_length=1, max_length=255)
    application_version: str | None = Field(default=None, min_length=1, max_length=100)
    pci_dss_scope: bool | None = None
    poc_name: str | None = Field(default=None, min_length=1, max_length=255)
    poc_email: Annotated[str, Field(max_length=2000), AfterValidator(normalize_poc_emails)] | None = None
    additional_comments: str | None = Field(default=None, max_length=4000)
    reason: str = Field(min_length=1, max_length=2000)


class CompleteIn(Strict):
    note: str | None = Field(default=None, max_length=2000)


class ApproveIn(Strict):
    force: ForceIn | None = None
    suitable_to_scan: bool | None = None   # required: the admin decides Yes / No when approving


class RejectIn(Strict):
    reason: str = Field(min_length=1, max_length=2000)

    @field_validator("reason")
    @classmethod
    def not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("A rejection reason is required")
        return v


class DismissIn(Strict):
    note: str | None = Field(default=None, max_length=2000)


class CancelIn(Strict):
    reason: str = Field(min_length=1, max_length=2000)


class ChangeRequestIn(Strict):
    request_type: Literal["cancel", "reschedule"]
    reason: str = Field(min_length=1, max_length=2000)
    proposed_start_date: date | None = None
    proposed_resource_id: uuid.UUID | None = None


class ChangeDecisionIn(Strict):
    approve: bool
    note: str | None = Field(default=None, max_length=2000)
    force: ForceIn | None = None


class ReportEntryOut(BaseModel):
    id: uuid.UUID
    report_type: str
    report_label: str
    report_url: str
    comments: str | None = None
    source: str = "manual"
    received_at: datetime
    is_current: bool = False


class BookingRequesterOut(BaseModel):
    """Requester view of THEIR OWN booking - anonymous resource only, no admin internals."""
    id: uuid.UUID
    application_name: str
    application_version: str
    activity_type_id: uuid.UUID
    activity_name: str
    duration_days: int | None
    days_planned: int | None = None        # planned working days (primary engineer)
    days_utilized: int | None = None       # actually worked, worked out automatically on completion (None until completed)
    completed_on: date | None = None
    additional_days: int
    pci_dss_scope: bool
    requires_resource: bool = True
    resource_id: uuid.UUID | None
    resource_display_name: str | None
    reports: list[ReportEntryOut] = Field(default_factory=list)   # every report shared for the booking, newest first
    resource_names: list[str] = Field(default_factory=list)   # engineers' names; only set on the requester's own My Bookings views, never while pending
    start_date: date | None
    end_date: date | None
    product_id: uuid.UUID | None = None
    product_name: str | None = None
    implementation_id: uuid.UUID | None = None
    implementation_name: str | None = None
    is_mine: bool = True
    is_poc: bool = False
    requester_name: str | None = None
    poc_name: str
    poc_email: str
    additional_comments: str | None
    status: str
    status_label: str
    submitted_at: datetime
    expires_at: datetime | None
    rejection_reason: str | None
    cancellation_reason: str | None
    report_shared: bool = False
    report_type: str | None = None
    report_comments: str | None = None
    report_url: str | None = None
    report_shared_at: datetime | None = None
    concluded_at: datetime | None = None       # engineer finished their part but the booking is not completed yet
    concluded_note: str | None = None
    pending_change_request: dict | None = None


class BookingAdminOut(BookingRequesterOut):
    utilization: list[dict] = []
    deleted_at: datetime | None = None
    deleted_by_name: str | None = None
    deleted_reason: str | None = None
    pending_dismissed_at: datetime | None = None
    pending_dismissed_by_name: str | None = None
    pending_dismissed_reason: str | None = None
    suitable_to_scan: bool | None = None   # None = not decided
    resource_code: str | None
    engineer_name: str | None
    requester_id: uuid.UUID
    requester_email: str
    source: str
    is_force_allocated: bool
    needs_review: bool
    duration_overridden: bool
    base_duration_snapshot: int | None
    approved_by: uuid.UUID | None
    approved_at: datetime | None
    rejected_by: uuid.UUID | None
    rejected_at: datetime | None
    cancelled_by: uuid.UUID | None
    cancelled_at: datetime | None
    version: int
    open_conflicts: int = 0
    # Additional resources blocked by an admin multi-resource booking (primary is resource_code/engineer_name)
    extra_resources: list[dict] = Field(default_factory=list)
    initiation_email_sent_at: datetime | None = None
    initiation_email: dict | None = None   # state / schedule; filled on the booking detail only


def report_entries(b) -> list[ReportEntryOut]:
    if not b.report_shared:
        return []
    labels = {"V1": "Not Met Report", "Met": "Met Report"}
    return [ReportEntryOut(id=r.id, report_type=r.report_type, report_label=labels.get(r.report_type, r.report_type), report_url=r.report_url,
                           comments=r.comments, source=r.source, received_at=r.received_at, is_current=(i == 0))
            for i, r in enumerate(b.reports)]


def _days(b) -> dict:
    rows = list(getattr(b, "utilization", None) or [])
    row = next((u for u in rows if u.resource_id == b.resource_id), rows[0] if rows else None)
    return {"days_planned": row.planned_days if row else b.duration_days, "days_utilized": row.utilized_days if row else None,
            "completed_on": row.worked_until if row else None}


def booking_requester_out(b, pending_cr=None, viewer_id=None, viewer_email=None, show_engineers=False) -> BookingRequesterOut:
    """``viewer_id`` set => a product colleague may be viewing: flag ownership, show the requester's name only."""
    mine = viewer_id is None or b.requester_id == viewer_id
    names: list[str] = []
    if show_engineers and b.status != BookingStatus.PENDING:
        names = [r.engineer_name or r.display_name for r in ([b.resource] if b.resource else []) + list(b.extra_resources)]
    return BookingRequesterOut(
        id=b.id, application_name=b.application_name, application_version=b.application_version,
        activity_type_id=b.activity_type_id, activity_name=b.activity_name_snapshot, duration_days=b.duration_days,
        additional_days=b.additional_days, pci_dss_scope=b.pci_dss_scope, requires_resource=b.requires_resource,
        resource_id=b.resource_id, resource_display_name=b.resource.display_name if b.resource else None, resource_names=names,
        reports=report_entries(b), **_days(b),
        start_date=b.start_date, end_date=b.end_date,
        product_id=b.product_id, product_name=b.product.name if b.product else None,
        implementation_id=b.implementation_id, implementation_name=b.implementation.name if b.implementation else None,
        is_mine=mine, is_poc=(not mine) and email_in_list(viewer_email, b.poc_email), requester_name=b.requester.full_name if b.requester else None,
        poc_name=b.poc_name, poc_email=b.poc_email, additional_comments=b.additional_comments, status=b.status,
        status_label=BookingStatus.LABELS[b.status], submitted_at=b.submitted_at, expires_at=b.expires_at,
        rejection_reason=b.rejection_reason, cancellation_reason=b.cancellation_reason,
        pending_change_request=pending_cr, report_shared=b.report_shared, report_type=b.report_type,
        report_comments=b.report_comments, report_url=b.report_url, report_shared_at=b.report_shared_at,
        concluded_at=b.concluded_at, concluded_note=b.concluded_note,
    )


def booking_admin_out(b, pending_cr=None, open_conflicts: int = 0) -> BookingAdminOut:
    base = booking_requester_out(b, pending_cr).model_dump()
    return BookingAdminOut(
        **base, suitable_to_scan=b.suitable_to_scan, resource_code=b.resource.code if b.resource else None,
        engineer_name=b.resource.engineer_name if b.resource else None, requester_id=b.requester_id,
        requester_email=b.requester.email, source=b.source,
        is_force_allocated=b.is_force_allocated, needs_review=b.needs_review, duration_overridden=b.duration_overridden,
        base_duration_snapshot=b.base_duration_snapshot, approved_by=b.approved_by, approved_at=b.approved_at,
        rejected_by=b.rejected_by, rejected_at=b.rejected_at, cancelled_by=b.cancelled_by, cancelled_at=b.cancelled_at,
        utilization=[{"resource_id": str(u.resource_id), "planned_days": u.planned_days, "utilized_days": u.utilized_days,
                      "worked_from": u.worked_from.isoformat(), "worked_until": u.worked_until.isoformat(),
                      "resource": next((r.display_name for r in ([b.resource] if b.resource else []) + list(b.extra_resources) if r.id == u.resource_id), None),
                      "engineer_name": next((r.engineer_name for r in ([b.resource] if b.resource else []) + list(b.extra_resources) if r.id == u.resource_id), None)}
                     for u in (getattr(b, "utilization", None) or [])],
        deleted_at=b.deleted_at, deleted_reason=b.deleted_reason,
        pending_dismissed_at=b.pending_dismissed_at, pending_dismissed_reason=b.pending_dismissed_reason,
        pending_dismissed_by_name=(b.pending_dismissed_by_user.full_name if b.pending_dismissed_by_user else None),
        deleted_by_name=(b.deleted_by_user.full_name if b.deleted_by_user else None),
        version=b.version, open_conflicts=open_conflicts, initiation_email_sent_at=b.initiation_email_sent_at,
        extra_resources=[{"id": str(r.id), "code": r.code, "display_name": r.display_name, "engineer_name": r.engineer_name}
                         for r in b.extra_resources],
    )


# ---------------------------------------------------------------- conflicts / audit / email / settings
class ConflictResolveIn(Strict):
    resolution_note: str = Field(min_length=1, max_length=2000)


class AuditOut(ORM):
    id: uuid.UUID
    booking_id: uuid.UUID | None
    entity_type: str
    entity_id: str | None
    action: str
    previous_value: Any
    new_value: Any
    actor_id: uuid.UUID | None
    actor_email: str | None
    actor_role: str | None
    acted_by_email: str | None = None
    reason: str | None
    request_id: str | None
    ip_address: str | None
    created_at: datetime


class TemplateOut(ORM):
    id: uuid.UUID
    key: str
    name: str
    subject_template: str
    body_template: str
    body_format: str
    layout: str
    accent: str
    is_active: bool
    updated_at: datetime


class TemplateUpdate(Strict):
    subject_template: str | None = Field(default=None, min_length=1, max_length=300)
    body_template: str | None = Field(default=None, min_length=1, max_length=60000)
    body_format: Literal["text", "html"] | None = None
    layout: Literal["classic", "minimal", "banner"] | None = None
    accent: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    is_active: bool | None = None


class DetailsPreviewIn(Strict):
    details: str = Field(max_length=20000)


class EmailLogOut(ORM):
    id: uuid.UUID
    template_key: str
    booking_id: uuid.UUID | None
    recipient: str
    subject: str
    status: str
    attempts: int
    max_attempts: int
    next_attempt_at: datetime
    last_error: str | None
    provider: str | None = None
    sent_at: datetime | None
    created_at: datetime


class PreferencesIn(Strict):
    """Personal look of the app. A field that is sent replaces the saved choice; null goes back to the organisation default."""
    ui_style: Literal["A", "B"] | None = None
    ui_mode: Literal["light", "dark", "system"] | None = None


class SettingsUpdate(Strict):
    values: dict[str, Any]
