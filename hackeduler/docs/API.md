# REST API

Interactive OpenAPI documentation is served at **`/api/docs`** (Swagger UI) and `/api/redoc`. The machine-readable
schema is at `/api/openapi.json`.

## Conventions

- **Auth:** `POST /api/auth/login` sets an HttpOnly session cookie (`hackeduler_session`) and a CSRF cookie (`hackeduler_csrf`).
  Every `POST/PUT/PATCH/DELETE` must send `X-CSRF-Token: <value of hackeduler_csrf>`.
- **Roles:** all `/api/admin/*` endpoints require the Admin role. Everything else requires any authenticated user.
- **Errors:** `{"error": {"code": "...", "message": "...", "details": ..., "request_id": "..."}}`

| Status | Typical codes |
|---|---|
| 401 | `not_authenticated`, `invalid_credentials` |
| 403 | `forbidden`, `csrf_failed` |
| 404 | `not_found` (also returned for other requesters' bookings) |
| 409 | `resource_unavailable`, `override_required`, `invalid_state`, `booking_expired`, `duplicate_request`, `concurrent_update` |
| 422 | `validation_error`, `past_date`, `override_reason_required`, `confirmation_required`, `no_changes` |
| 429 | `rate_limited` |

- **Correlation:** send `X-Request-ID` (≤64 chars, `[A-Za-z0-9-_.]`) or one is generated. It is echoed in the
  response and stored on audit entries.
- Dates are ISO `YYYY-MM-DD`; timestamps are ISO-8601 UTC.

## Authentication

| Method | Path | Description |
|---|---|---|
| POST | `/api/auth/login` | `{email, password}` → `{user, csrf_token}` + cookies. Rate limited |
| POST | `/api/auth/logout` | Revokes all sessions of the user |
| GET | `/api/auth/me` | Current user + CSRF token + `ui_defaults` (the organisation's default look). The user carries `ui_style` / `ui_mode` (null = default) |
| GET | `/api/auth/ui-defaults` | Public. `{style: "A"\|"B", mode: "light"\|"dark"\|"system"}`, so the sign-in page matches the organisation default |
| PATCH | `/api/auth/preferences` | `{ui_style?: "A"\|"B"\|null, ui_mode?: "light"\|"dark"\|"system"\|null}`. Saves the signed-in person's own look; a field that is sent replaces the saved value, null returns to the default (refused while an admin is acting as the user) |
| POST | `/api/auth/change-password` | `{current_password, new_password}` (refused while an admin is acting as the user) |
| POST | `/api/auth/act-as/{user_id}` | Admin only. Start acting as an active non-admin user. Time-limited (`HACKEDULER_ACT_AS_MINUTES`, default 60); `/api/auth/me` then returns `acting_as`. Audited (`admin.act_as_started`) |
| POST | `/api/auth/act-as/exit` | End acting and return to the admin's own session (`admin.act_as_ended`). Sign-out while acting does the same and never revokes the user's own sessions |

## Single sign-on (public)

| Method | Path | Description |
|---|---|---|
| GET | `/api/auth/sso/providers` | Enabled providers `{slug, display_name, provider_type}`, `local_login_mode`, `auto_redirect` |
| GET | `/api/auth/sso/{slug}/login[?next=/path]` | 302 to the IdP (sets the encrypted `hackeduler_sso_tx` cookie) |
| GET | `/api/auth/sso/{slug}/callback` | Redirect URI to register at the IdP. On success: session cookies + 302 to `next`; on failure: 302 to `/login?sso_error=<code>` |

`POST /api/auth/login` returns **403 `local_login_disabled`** when the password policy forbids it.
`POST /api/auth/logout` returns `sso_logout_url` when the provider has single logout enabled.

## Requester (any authenticated user)

| Method | Path | Description |
|---|---|---|
| GET | `/api/resources` | Anonymous resources `{id, code, display_name, is_active}` |
| GET | `/api/activity-types` | Active activity types that are visible to requesters, each with `yearly_limit` and, when limited, `quota` `{year, limit, used, remaining}` for the current year (types marked admin-only are never listed and cannot be booked or previewed by requesters) |
| GET | `/api/holidays?start&end` | Holidays |
| GET | `/api/settings/public` | Timezone, today, working weekdays, expiry and cancellation policy |
| GET | `/api/calendar?start&end[&activity_type_id]` | Anonymous availability grid (≤ ~6 months). With `activity_type_id`, free days from which the activity would not fit are `limited`. Days before today carry `past: true` and are never fit-checked (they cannot start a booking) |
| POST | `/api/availability/auto` | `{activity_type_id, start_date?, additional_days?}` → the resource that would be assigned, end date, or `suggested_start_date` |
| POST | `/api/availability/check` | Slot calculation for a specific resource |
| POST | `/api/bookings` | Submit booking. `resource_id` optional (omit = auto-assign); `start_date` optional for activities without a resource; `implementation_id` optional (must belong to the product); `product_id` optional - one of the requester's products, default their primary one (403 otherwise). 409 `no_resource_available` includes `suggested_start_date` |
| GET | `/api/bookings/mine?status&q&scope=mine\|product&implementation_id` | Own bookings, or all bookings of the caller's product |
| GET | `/api/bookings/{id}` | Own or same-product booking (404 otherwise); `is_mine` tells whether the caller may change it |
| GET | `/api/me/implementations` | The caller's primary product and its active implementations, plus `products[]` (every product they belong to, primary first, each with its active implementations) |
| GET | `/api/bookings/{id}/history` | Filtered status / change-request history |
| POST | `/api/bookings/{id}/cancel` | `{reason}`. Direct cancel of own **pending** booking (if policy allows) |
| POST | `/api/bookings/{id}/change-requests` | `{request_type: cancel\|reschedule, reason, proposed_start_date?, proposed_resource_id?}` |
| GET | `/api/me/dashboard` | Requester dashboard data |

### Calendar cell states

`available` (green), `limited` (yellow, which needs `activity_type_id`), `reserved` (blue, pending), `occupied`
(red, approved/completed), `non_working` (grey, with `reason` = `weekend|holiday|leave` and a `label` for holidays),
and `inactive` (grey). For requesters, cells include `bookings` only when `mine: true`.

### Availability check

```http
POST /api/availability/check
{"resource_id": "…", "activity_type_id": "…", "start_date": "2027-03-01", "additional_days": 0}
```
```json
{
  "available": false,
  "duration_days": 8, "start_date": "2027-03-01", "end_date": "2027-03-11",
  "work_dates": ["2027-03-01", "2027-03-02", "2027-03-04", "…"],
  "reason": "overlapping_booking",
  "message": "The selected resource is no longer available for the requested dates. Please select another resource or date.",
  "issues": [{"type": "overlapping_booking", "message": "…", "dates": ["2027-03-04"]}],
  "suggested_start_date": "2027-03-12",
  "alternative_resources": [{"id": "…", "display_name": "Resource 02"}]
}
```

### Submit booking

`BookingCreate` accepts **only**: `application_name, application_version, activity_type_id, pci_dss_scope,
resource_id, start_date, poc_name, poc_email, additional_comments?, additional_days?`. Any other field (`end_date`,
`duration_days`, `status`, `force`, …) is rejected with 422. The end date, duration, UUID v4 id and status
(`pending_approval`) come from the server. A 201 response returns the booking; a 409 `resource_unavailable` means
the slot was taken.

## Resource (security engineer role)

Role `resource` (created by an admin with a linked security resource). These users are refused on every requester
and admin endpoint; the resource id always comes from their account, never from the request. Bookings of other
resources answer 404.

| Method | Path | Description |
|---|---|---|
| GET | `/api/resource/dashboard` | Counts (assigned, in progress, upcoming, completed, reports shared V1/Met, reports to share, upcoming leaves) and short lists |
| GET | `/api/resource/team-calendar?month=&week=&resource_id=` | **Team leads only** (resource users with `is_lead`; 403 for everyone else): the same read-only data as the admin Team Calendar |
| GET | `/api/resource/calendar?month=YYYY-MM&week=YYYY-MM-DD` (`week` = just that Monday-first week) | Month grid (Monday-first weeks) for the signed-in resource: per day `state` (booked, conflict, leave, holiday, weekend, tentative, free), booking ids, holiday and leave; plus booking details and a summary (working days, booked, leave, free, on hold, holidays, clashes). Defaults to the current month; bad month -> 422 |
| GET | `/api/resource/today` | Login reminder: my confirmed reservation days for today (bookings + leave) |
| GET | `/api/resource/pending-completion` | Login reminder: my approved bookings whose end date has passed (`count`, `items` with `days_ago`) |
| POST | `/api/resource/bookings/{id}/complete`, `/api/resource/pending-completion/complete-all` | Close my own ended booking(s) (audited `booking.completed`; before the end date a comment is required, see below) |
| GET | `/api/resource/bookings?status&report=shared\|pending&q` | Approved / completed bookings that use their resource (as primary or additional) |
| GET | `/api/resource/bookings/{id}` | One assigned booking |
| PATCH | `/api/resource/bookings/{id}` | The assigned engineer edits the DETAILS of their own approved booking: any of `application_name, application_version, pci_dss_scope, poc_name, poc_email, additional_comments` plus **required** `reason` (dates, activity, resource and product are refused). Audited under the engineer; sends the "Booking Updated" email naming them |
| PUT | `/api/resource/bookings/{id}/report` | `{report_shared, report_type: V1\|Met, report_url, report_comments?, notify_poc?}` - the report sharing record; `notify_poc: true` (with `report_shared`) also emails the POC |
| POST | `/api/resource/notes` | `{note_date, note}` - private note on a calendar day (any date, up to 2000 characters). Notes come back inside `/calendar` (`days[].notes`) |
| PUT / DELETE | `/api/resource/notes/{id}` | Edit `{note}` / delete one of your own notes (404 for anyone else's) |
| GET / POST | `/api/resource/leaves` | Own upcoming leave; `{start_date, end_date, leave_type?, reason?}` (upcoming dates only). The leave is just recorded: overlapping bookings are NOT changed, flagged or emailed (response `overlapping_bookings` is a count for information; admin-entered leave still flags bookings). Leave types offered: Annual, Casual, Personal, Sick leave, Training, Public duty, Other. **Personal leave is limited to 2 working days per calendar year** (weekends and holidays don't count; cancelling frees the quota); over the limit -> 422. `/calendar` also returns `leave_types` and `personal_leave {year, limit, used}` |
| DELETE | `/api/resource/leaves/{id}` | Cancel own leave |

Every booking payload (requester, admin and resource views) carries `report_shared`, `report_type`, `report_comments`,
`report_url` and `report_shared_at`, so the report state is visible to all roles; requesters can only read it.

## Admin

### Bookings

| Method | Path | Description |
|---|---|---|
| GET | `/api/admin/calendar?start&end[&activity_type_id]` | Grid with engineer names, booking details, overlap flags, leave and booking list; same `limited` fit check and `past: true` flag as the requester grid |
| GET | `/api/admin/bookings?status&resource_id&activity_type_id&q&start&end&needs_review&pci&report_shared&report_type&sort_by&sort_dir&limit&offset` | Search / filter. `report_type` is V1 or Met. `sort_by` (id, application, version, product, activity, pci, resource, dates, poc, requester, submitted, status, report) with `sort_dir` asc or desc orders the whole result before paging. The response also has `summary` `{total, pci, non_pci, report_shared, report_not_shared}` counting everything that matches the filters |
| GET | `/api/admin/bookings/{id}` | Booking, status history, locks, audit, conflicts, change requests, emails |
| POST | `/api/admin/availability/check` | Like the requester check plus `exclude_booking_id`, booking ids and inactive resources |
| POST | `/api/admin/availability/range` | Actual working days of a typed start–end range (weekends, holidays and the resource's leave excluded); `resource_id` optional (no leave check without one) |
| POST | `/api/admin/bookings` | Manual allocation (`poc_email` may list several addresses separated by commas, max 10; every one is notified): `BookingCreate` + `duration_days?`, `end_date?`, `reason?`, `force?`, `additional_resource_ids?` / `additional_resources?` (`[{resource_id, start_date?, working_days? | end_date?}]`; up to 10 more resources in the **same** booking. With no dates an extra resource is blocked for the same dates; with its own start date and working days it takes a separate slice, e.g. main resource 5 days + second resource 3 days the following week - the booking then covers the sum of the slices; all-or-nothing, 409 `resource_unavailable` naming the busy one; no Force Allocate). Admin bookings are always created **Approved** (`initial_status` is accepted but ignored) |
| PUT | `/api/admin/bookings/{id}/report` | Record report sharing: `{report_shared, report_type: V1\|Met, report_url, report_comments?, notify_poc?}`. `notify_poc: true` (the "Inform the POC?" Yes) also sends the `report_shared_poc` email. Type and `report_url` (absolute https link, e.g. SharePoint) are required when shared; only approved or completed bookings. Audited (`booking.report_updated`) |
| POST | `/api/admin/bookings/{id}/send-initiation-email` | Send (or re-send) the Activity initiation email now. 409 unless the booking is approved and has a start date. The booking detail carries `initiation_email` `{state: sent\|scheduled\|disabled\|not_applicable, sent_at, scheduled_for, days_before, can_send}` |
| PATCH | `/api/admin/bookings/{id}` | Modify / reassign / reschedule: any of `resource_id, start_date, activity_type_id, additional_days, duration_days, end_date, recalculate, application_*, pci_dss_scope, poc_*, additional_comments`, **`additional_resources`** (the FULL list `[{resource_id, start_date?, working_days?\|end_date?}]` of extra resources to block; `[]` releases them all; omit to keep them; required together with a schedule change on a multi-resource booking; no Force Allocate), plus **required** `reason` and optional `force`, and optional **`notify`** (default `true`; `false` saves the change but sends **no** email to anyone, audited as `booking.modified_no_email`; the admin screen asks "Notify about this change?" before saving). Otherwise the POC, every engineer on the booking and any engineer taken off it are emailed; the audit log records `booking.resources_changed`. An administrator can modify a booking in **any status**: pending, approved and completed bookings in full (a completed booking keeps its status; every edit in any status sends the "Booking Updated" email); rejected, cancelled and expired bookings hold no reservation, so only details and product (schedule/resource fields return 409 `invalid_state`) |
| POST | `/api/admin/bookings/{id}/approve` | `{suitable_to_scan, force?}`. **`suitable_to_scan` (true/false) is required**; 422 `scan_decision_required` without it. Revalidates. 409 `override_required` on conflict |
| POST | `/api/admin/bookings/{id}/reject` | `{reason}` (required) |
| POST | `/api/admin/bookings/{id}/cancel` | `{reason}` |
| GET | `/api/admin/change-requests?status` | Requester change requests |
| POST | `/api/admin/change-requests/{id}/decide` | `{approve, note?, force?}` (note required when declining) |
| POST | `/api/admin/jobs/run` | Run the expiry and completion sweeps now |

### Force Allocate

1. Send the request without `force`. If there is a conflict or restriction you get:
   ```json
   {"error": {"code": "override_required", "message": "…", "details": {
     "requires_force": true,
     "warning": "Warning: This allocation conflicts with an existing booking or resource restriction. …",
     "issues": [{"type": "overlapping_booking", "message": "…", "dates": ["…"], "booking_ids": ["…"]}],
     "conflicting_bookings": [{"id": "…", "application_name": "…", "status": "approved", "poc_email": "…"}],
     "plan": {"start_date": "…", "end_date": "…", "duration_days": 8, "work_dates": ["…"]}}}}
   ```
2. After showing the warning, resend the same request with `"force": {"confirm": true, "reason": "<mandatory>"}`.
   - A non-admin caller gets **403** (audited). A missing confirmation gets 422 `confirmation_required`; a blank
     reason gets 422 `override_reason_required`.

### Products

| Method | Path | Description |
|---|---|---|
| GET/POST | `/api/admin/products` | List (with implementations and usage counts) / create `{name, description, tags}` (`tags`: up to 20 strings of at most 40 characters; trimmed, case-insensitive duplicates dropped) |
| PATCH/DELETE | `/api/admin/products/{id}` | Edit / (de)activate / delete (only when unused) |
| POST | `/api/admin/products/{id}/implementations` | Add an implementation |
| PATCH/DELETE | `/api/admin/implementations/{id}` | Edit / (de)activate / delete (only when unused) |

Users accept `product_id` / `implementation_id` on create and update. Bookings (admin create/modify) accept them too.
`GET /api/admin/bookings` filters by `product_id`, `implementation_id` and `requires_resource`. `POST /api/admin/bookings/{id}/complete`
completes any approved booking (nothing completes bookings automatically any more). The dashboard accepts `product_id` and returns `product_distribution`,
`implementation_distribution` and `product_month_matrix`.

### Conflicts and audit

| Method | Path | Description |
|---|---|---|
| GET | `/api/admin/conflicts?status=open\|resolved&conflict_type&booking_id` | Conflict register |
| POST | `/api/admin/conflicts/{id}/resolve` | `{resolution_note}` |
| GET | `/api/admin/audit?booking_id&actor&action&entity_type&start&end&limit&offset` | Read-only audit log (no write endpoints exist) |

### Configuration

| Method | Path | Description |
|---|---|---|
| GET/POST | `/api/admin/resources` | List / add (identifier auto-assigned). `visible_to_requesters` (default true); false makes the resource admin-only: absent from requester `/api/resources`, calendar and dashboard, skipped by automatic assignment, and 404 if a requester selects it |
| DELETE | `/api/admin/resources/{id}` | Delete. 409 `resource_in_use` while it has pending/approved bookings (details list them). Never-booked resources are removed with their leave; otherwise archived (`mode: archived`) |
| GET | `/api/admin/resources?include_deleted=true` / POST `/api/admin/resources/{id}/restore` | Show / restore archived resources (restored as inactive) |
| PATCH | `/api/admin/resources/{id}` | Edit. Deactivate: `{"is_active": false}` (immediately) or `{"inactive_from": "YYYY-MM-DD"}` (from a date, today or later). `{"inactive_from": null}` cancels a scheduled deactivation; `{"is_active": true}` reactivates. Optional `reason`. The response lists flagged bookings |
| GET | `/api/admin/resources/{id}/allocation` | Engineer's bookings and leave |
| GET/POST | `/api/admin/activity-types[?include_deleted=true]` | List / add. Fields include `visible_to_requesters` (false = admin-only), `yearly_limit` (positive integer, null = unlimited), `initiation_email_enabled`, `initiation_days_before` (null = global setting) and `initiation_details` (null = built-in checklist, returned as `initiation_details_default`) |
| POST | `/api/admin/activity-types/details-preview` | `{details}` -> `{html, plain}`: how the "Details to ask the POC for" text (rich HTML with tables, or older plain text) will look in the Activity initiation email; cleaned exactly as when sent |
| GET | `/api/admin/activity-types/{id}/quota[?year=]` | `{quota}`: yearly balance `{year, limit, used, remaining}` (null = unlimited); shown on Manual Allocation |
| PATCH | `/api/admin/activity-types/{id}` | Edit / (de)activate / hide. Durations must be positive integers |
| DELETE | `/api/admin/activity-types/{id}` | Remove. Never-used types are deleted (`mode: removed`); types in booking history are archived (`mode: archived`: hidden everywhere, not bookable, existing bookings unchanged, name reusable) |
| GET/POST | `/api/admin/holidays[?year]` | List / add. Response includes `flagged_bookings` |
| PATCH/DELETE | `/api/admin/holidays/{id}` | Edit / delete (flags affected bookings) |
| POST | `/api/admin/holidays/import` | multipart `file` (.csv/.xlsx, columns `name,date,description`, ≤2 MB, ≤1000 rows) |
| GET/POST | `/api/admin/leaves` | List (`resource_id, start, end, include_cancelled`) / add |
| PATCH/DELETE | `/api/admin/leaves/{id}` | Edit / cancel (flags affected bookings) |
| GET/POST | `/api/admin/users[?include_deleted=true]`, PATCH `/api/admin/users/{id}` | User management. A requester has one primary `product_id` plus optional `extra_product_ids[]` (needs a primary): they can book under and see the bookings of every one of them. Responses carry `products[]` (primary first). Clearing the primary clears the extras |
| DELETE | `/api/admin/users/{id}` | Delete. Users with no activity are removed; users with history are archived (can't sign in, hidden, email reusable). Can't delete yourself or the last active admin |
| POST | `/api/admin/users/{id}/restore` | Restore an archived user (restored disabled) |
| GET/PUT | `/api/admin/settings` | `{values: {key: value}}`. Secrets are never accepted or returned. Mail keys: `email_primary` / `email_fallback` (`smtp`\|`ses`\|`none`), `ses_region`, `ses_configuration_set`, `smtp_*`; the GET also returns `email_chain` (the services in use, in order) |
| GET | `/api/admin/team-calendar?month=YYYY-MM&week=YYYY-MM-DD&resource_id=` | Admin Team Calendar: month grid (Monday-first weeks) with, per day, every resource's activity (`entries`: resource, engineer, application, activity, status, tentative flag, dates), `leaves` (resource, leave type), holiday and weekend flags, and `free` (resources that are active, not booked/on hold and not on leave that working day; empty on weekends and holidays); plus a summary and the resource list. `resource_id` limits it to one resource `week` (any date) returns just the Monday-first week containing it instead of a month (response has `week` = that Monday). |
| POST | `/api/admin/settings/test-email` | `{to, provider?: smtp\|ses}` - sends a test message immediately through one service (or the configured chain) and returns `{ok, provider, error}`. Audited (`email.test_sent`) |
| GET | `/api/admin/email-templates`, `/api/admin/email-templates/variables` | Templates and allowed variables |
| PUT | `/api/admin/email-templates/{key}` | Edit: `subject_template`, `body_template`, `body_format` (`text`/`html`), `layout` (`classic`/`minimal`/`banner`), `accent` (`#rrggbb`), `is_active` (unknown variables are rejected) |
| POST | `/api/admin/email-templates/{key}/preview` | Render with sample data (accepts unsaved `body_template`/`layout`/`accent`); returns `subject`, `body` (plain) and `html` (full layout, logo inlined) |
| GET | `/api/admin/email-logs?status&booking_id&recipient` | Delivery log |
| POST | `/api/admin/email-logs/{id}/retry` | Requeue |

### Single sign-on administration

| Method | Path | Description |
|---|---|---|
| GET/PUT | `/api/admin/sso/settings` | `local_login_mode` (`all`/`admins_only`/`disabled`), `public_base_url`, `sso_auto_redirect` (with lockout safeguards) |
| GET | `/api/admin/sso/presets` | Defaults and set-up help for Entra ID, Okta, Google, Keycloak, Generic |
| GET/POST | `/api/admin/sso/providers` | List / create (created disabled). `client_secret` is write-only; responses expose `has_client_secret` and `redirect_uri` |
| GET/PATCH/DELETE | `/api/admin/sso/providers/{id}` | Edit (`client_secret` to replace, `clear_client_secret` to remove), enable/disable, delete (unlinks users) |
| GET | `/api/admin/sso/providers/{id}/recent-logins` | Last 25 SSO sign-ins/failures with groups received, matched groups, role changes and skip reasons |
| POST | `/api/admin/sso/providers/{id}/test` | Checks discovery, issuer, JWKS, algorithms, PKCE support, secret |

`POST /api/admin/users` accepts no `password` to create an SSO-only account. `PATCH /api/admin/users/{id}` also
accepts `remove_password` and `unlink_sso`.

### Reports

| Method | Path | Description |
|---|---|---|
| GET | `/api/admin/dashboard?start&end&product_id&tag` (`tag` keeps bookings whose product or implementation carries that tag, case-insensitive; the CSV/Excel export accepts the same `tag`) | KPIs (today) + charts (range): monthly utilisation (`planned_days`, `actual_days`, `capacity_days`, `utilization_pct` = actual / capacity, `planned_pct`), activity distribution, status distribution, resource allocation, monthly volume |
| GET | `/api/admin/reports/bookings.csv` / `.xlsx` `?status&start&end&resource_id` | Export (formula-injection safe, audited) |

### Suitable to scan
Admin-only per-booking decision (`suitable_to_scan`: true, false, or null = not decided). Set when approving (required), at manual allocation (`POST /api/admin/bookings` field `suitable_to_scan`, default false), or later via PATCH. `GET /api/admin/bookings` and the CSV/Excel exports accept `scan=yes|no|none` and sort key `scan`; exports have a "Suitable to Scan" column. Requesters and engineers never see it.

### My Bookings includes POC bookings
`GET /api/bookings/mine?scope=mine` returns bookings I made **plus** bookings whose POC email list contains my login email (case-insensitive; comma, semicolon or space separated). Each row has `is_mine` (I am the requester) and `is_poc` (I am only the POC). A POC may open the booking and its history, and may `POST /api/bookings/{id}/cancel` (when direct cancel of pending bookings is on) and `POST /api/bookings/{id}/change-requests`; they cannot edit details. Anyone else still gets 404.

### Engineer names in My Bookings
`GET /api/bookings/mine` and `GET /api/bookings/{id}` add `resource_names` (the engineers' names, primary resource first, then extra resources) once a booking is no longer pending; while pending it is `[]` and only the anonymous `resource_display_name` ("Resource 01") is shown. Visible to the requester, a POC and product colleagues viewing the booking. Engineer emails and the calendar/availability endpoints stay anonymous.

### Spark report feed
`POST /api/integrations/spark/reports` (no browser session; header `X-API-Key`). Body: `booking_id`, `report_name` (`Met Report` | `Not Met Report`, case-insensitive), `report_url` (https, on an allowed host, default `sharepoint.com`), optional `comments`.
Every call is a new report unless its type and link equal the booking's current report (a retry): `{"status":"saved"}` makes it the current report, keeps earlier ones in `reports[]` (newest first, `is_current`, `source` = `spark`|`manual`) and sends the usual "report shared" email (To: POC + requester, Cc: admins + engineers); `{"status":"duplicate"}` changes nothing and sends nothing.
Errors: 401 `invalid_api_key`, 403 `integration_disabled` / `ip_not_allowed`, 404 booking, 409 `booking_not_reportable` (only approved/completed), 422 `invalid_report_name` / `invalid_report_url` / `report_url_not_allowed`. Every call is logged as audit action `spark.call`.
Admin: `GET/PUT /api/admin/integrations/spark` (`enabled`, `base_url`, `allowed_ips`, `allowed_hosts`; recent calls), `POST /api/admin/integrations/spark/key` (returns `api_key` once). Manual report edits add to the same `reports[]` list.

### Engineer pending actions
`GET /api/admin/pending-actions` (admin only). Returns `as_of`, `counts` (`total`, `complete`, `report`, `engineers_with_items`, `engineers_without_items`) and `engineers[]` (`resource_id`, `code`, `name`, `items[]`). Item `kind` is `complete` (approved, end date passed) or `report` (completed, no report shared); items carry `booking_id`, `application_name`, `application_version`, `activity_name`, `start_date`, `end_date`, `days_since_end`, `status`. A booking with several engineers appears under each.

### Host header and comment characters
Requests whose `Host` is not in the allowed list (`HACKEDULER_ALLOWED_HOSTS`, filled by `deploy.sh`) get `400 {"error":{"code":"invalid_host"}}`. Any text field in a JSON request body containing `<` or `>` gets `422 validation_error` ("Fields cannot contain the < or > characters."). Exempt: fields whose name contains `password`, `secret`, `token` or `api_key`, and the rich-text e-mail/activity editors (`*_template`, `details`, `initiation_details*`).

### Change-request emails
The admin email "Cancellation / reschedule request" names the person who sent the request (the booking owner or a POC) as **Requester**, and `GET /api/admin/change-requests` items carry `requested_by_name`.

### Spark: mark a booking completed (`POST /api/integrations/spark/bookings/status`)
When a resource moves a job to **Ready for Review** in Spark, Spark calls this to complete the booking. Same `X-API-Key` header and "Where Spark calls from" list as the report feed; it has its own switch (Admin → Integrations → Spark – mark bookings completed, **off by default**).

```
POST /api/integrations/spark/bookings/status
X-API-Key: hk_spark_...
Content-Type: application/json

{ "booking_id": "<booking id>", "status": "Completed", "comments": "Ready for Review in Spark" }
```
| Situation | HTTP | Answer |
|---|---|---|
| Approved booking | 200 | `{"status":"completed","booking_id":"..."}` |
| Already completed (retry) | 200 | `{"status":"already_completed",...}`, nothing changes |
| Pending / rejected / cancelled / expired | 409 | `invalid_state` |
| Unknown booking | 404 | `not_found` |
| `status` is not "Completed" | 422 | `invalid_status` |
| Wrong/missing key | 401 | `invalid_api_key` |
| Address not allowed / switch off | 403 | `ip_not_allowed` / `integration_disabled` |

The end date does not matter, no email is sent, the status history reads "Marked completed by Spark (Ready for Review)", and the audit log records `booking.completed` with source `spark`. The report call (`/reports`) is made afterwards, when the report is approved; it accepts approved and completed bookings.

### Delete / restore a booking (admin only)
- `POST /api/admin/bookings/{id}/delete` body `{"reason": "..."}` (required): soft delete. The booking disappears from every screen, report, calendar, count and API (requester, engineer, Spark), its reservation days are freed, open conflicts and pending change requests on it are closed, **nobody is emailed**. Nothing is erased: the row, status history and audit entry (`booking.deleted`) stay.
- `POST /api/admin/bookings/{id}/restore`: brings it back with the status it had and re-reserves its days; `409 resource_unavailable` if someone else has booked them meanwhile. Audit: `booking.restored`.
- `GET /api/admin/bookings?include_deleted=true` lists deleted bookings too (`deleted_at`, `deleted_by_name`, `deleted_reason`); `GET /api/admin/bookings/{id}` opens a deleted booking for an admin. Everyone else gets 404; non-admins get 403 on the two POSTs.

### Remove a booking from the pending-action lists (admin only)
- `POST /api/admin/bookings/{id}/dismiss-pending` body `{"note": "..."}` (note optional): "no action needed" (test / project work). The booking is hidden from the admin *Engineer pending actions* popup, each engineer's login reminder (`/api/resource/pending-completion`) and their dashboard "reports pending". **The booking itself is not deleted or changed** (status, calendars, reports, emails). Audit: `booking.pending_dismissed`. Repeating it is harmless.
- `POST /api/admin/bookings/{id}/undismiss-pending`: shows it in those lists again (`booking.pending_restored`).
- Booking objects carry `pending_dismissed_at`, `pending_dismissed_by_name`, `pending_dismissed_reason`.

### Days planned and utilised (automatic)
When a booking is completed (engineer, admin or Spark) the app saves, per engineer of the booking, the **working days from the planned start to the completion day** (weekends, holidays and that engineer's leave skipped; at least 1). Nobody enters it. Booking objects carry `days_planned`, `days_utilized` (null until completed) and `completed_on`; admin booking objects also carry `utilization[]` (per engineer: `planned_days`, `utilized_days`, `worked_from`, `worked_until`). `GET /api/admin/dashboard` `charts.monthly_utilization[]` adds `planned_days` and `actual_days`; `used_days` now counts the days actually worked for completed bookings and planned days for other approved bookings. Bookings completed before this version have no figure and keep counting their planned days.


## Hackie assistant (read-only)
| Method | Path | Notes |
|---|---|---|
| GET | `/api/assistant/status` | Any signed-in user: `{name, enabled, mode: rules\|ai, role, suggestions, greeting}` |
| POST | `/api/assistant/ask` | Any signed-in user, only while the chat is switched on. Body `{message (<=500), history[<=8 {role,text}], context}`. Returns `{text, table, sources, lookups, suggestions, context, mode, note, name}`. 403 `assistant_disabled` when off. Audited as `assistant.ask` / `assistant.ask_ai` |
| GET / PUT | `/api/admin/assistant` | Admin: `chat_enabled`, `ai_enabled`, `provider` (`anthropic`\|`openai`), `base_url`, `model`, `api_key` (write-only), `clear_key`, `daily_limit`, `timeout_seconds`. The key is never returned (only `has_key`, `key_hint`). |
| POST | `/api/admin/assistant/test` | Admin: one tiny request with the saved settings; stores and returns `{ok, message}` |

| GET | `/api/resource/pending-actions` | (engineer) The engineer's own to-do list, same shape as `/api/admin/pending-actions` but only this engineer: `kind: complete` (approved, end date passed) and `report` (completed, no report shared). Read-only; items an admin removed stay hidden |

| POST | `/api/resource/bookings/{id}/complete` | (engineer, own approved booking) Body `{note?}`. **Before the end date a `note` of 3–500 characters is required** (422 `completion_note_required`); it is stored in the status history and audit as `Completed early (planned end …): <note>`. After the end date the note is optional. 404 for someone else's booking, 409 if not approved |

| GET | `/api/admin/team-calendar`, `/api/resource/team-calendar` (team leads) | Each day now also has `scans`: bookings whose activity needs no resource (XBOW etc.; approved / completed / pending approval) running on that working day, kept apart from `entries`; they never affect `free`. `summary.scan_days` counts them. `resource_id=scans` returns only those (no entries, leave or free); a single `resource_id` returns none |

| POST | `/api/resource/bookings/{id}/conclude` | (engineer, own approved booking) Body `{note}` — **required**, 3–500 characters (422 `conclusion_note_required`). Marks the booking *concluded but not completed*: the status stays `approved` (calendar, availability, utilisation unchanged); `concluded_at`, `concluded_by`, `concluded_note` are stored (migration 0034) and returned on every booking view (requester, engineer, admin). 409 if already concluded or not approved. Completing later needs no early-completion comment. Concluded bookings stay in the pending-actions lists as *complete* items (`concluded: true`) |
| GET | `/api/resource/bookings` | Now ordered by start date, earliest first. It only returns approved and completed bookings (never cancelled, rejected, expired or pending) |

| GET | `/api/admin/bookings` | New `tab` filter: `open` (pending approval, approved, incl. concluded), `completed`, `closed` (cancelled, rejected, expired); combines with `status`. The reply carries `tab_counts` `{open, completed, closed}` computed for the other filters (not the tab or status). The screen opens on `tab=open` sorted by `dates` ascending |
| POST | `/api/admin/bookings/send-email` | (admin) Body `{booking_ids: [uuid] (1–50), subject (1–200, one line), message (1–5000), importance: low\|medium\|high (default low)}`. Sends **one email per booking** to that booking's POC address(es) (the same POC on two bookings gets two emails), Cc = the *admin notification recipients* setting (plus the always-Cc setting). `{{placeholders}}` in subject/message (e.g. `{{POC Name}}`, `{{Application Name}}`, `{{Booking ID}}`) are filled per booking; unknown ones → 422. Uses the editable template `admin_message_poc`. Medium/High show an importance tag in the email; High also sets the `X-Priority: 1` / `Importance: High` headers. Reply `{queued, skipped: [{booking_id, application_name, reason}]}` (bookings without a POC address are skipped). Audit `booking.admin_email`; the email appears in the booking's Emails tab. `importance` is stored on the email log (migration 0035) |
| POST | `/api/admin/bookings/{id}/conclude` | Body `{note}` (required, 3–500 chars): mark an approved booking *concluded but not completed* on the engineer's behalf. Same rules as the engineer endpoint |

| GET | `/api/admin/bookings` | (update) The search criteria **including `status`** are common to all tabs: `tab_counts` and `summary` cover the whole match across the tabs; `total` and `items` cover only the chosen `tab` |
