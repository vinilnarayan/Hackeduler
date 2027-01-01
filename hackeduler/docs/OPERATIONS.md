# Installation, deployment and operations

## 1. Production deployment checklist

1. Copy `.env.example` to `.env` and set:
   - `HACKEDULER_ENVIRONMENT=production`. Startup refuses a weak `HACKEDULER_SECRET_KEY` (<32 chars or a `dev-` value) or `HACKEDULER_COOKIE_SECURE=false`.
   - `HACKEDULER_SECRET_KEY` – random, ≥48 chars (`python -c "import secrets;print(secrets.token_urlsafe(48))"`).
   - `HACKEDULER_COOKIE_SECURE=true`.
   - `POSTGRES_PASSWORD`, plus the SMTP settings (`HACKEDULER_SMTP_*`; the password only in `HACKEDULER_SMTP_PASSWORD`).
   - `HACKEDULER_ENCRYPTION_KEY` – random and stable; encrypts SSO client secrets stored in the database.
   - `HACKEDULER_SEED=minimal`. This loads activity types, templates and settings only, with no demo accounts.
   - `HACKEDULER_APP_BASE_URL=https://<your host>`.
2. Choose the port, DNS name and HTTPS: `./deploy.sh --domain <name> --https files|auto`, or use your existing web server. See [`NETWORK.md`](NETWORK.md). Don't expose `backend` or `db` directly.
3. `docker compose up -d --build`. Leave out `--profile dev` in production so Mailpit doesn't start.
4. The first admin is created by `./deploy.sh` on the very first install (`admin@hackeduler.local`, or set
   `HACKEDULER_INITIAL_ADMIN_EMAIL`), and the generated password is printed once. To create or reset an admin later:
   `docker compose exec backend python -m app.manage create-admin you@corp.example`
5. Sign in, configure **Single Sign-On** (see `SSO.md`), then add resources (engineers), holidays (CSV/Excel import) and settings: admin notification recipients and sender.
   With SSO auto-provisioning, users don't need to be created manually.
6. Database role hardening: give the application a non-superuser role. See `DATABASE.md` → Immutability.

### Scaling notes

- The API is stateless. Run several backend replicas behind the proxy. The in-process rate limiter is then
  per-replica; use a shared limiter (e.g. a Redis-backed gateway policy) for strict global limits.
- More than one worker can run safely, because outbox rows are claimed with `FOR UPDATE SKIP LOCKED` and expiry
  uses `SKIP LOCKED`.

## 2. Configuration reference

Environment (`HACKEDULER_*`): see `.env.example`. Runtime settings, editable under **Admin → Settings** and stored in
`application_settings`:

| Key | Default | Meaning |
|---|---|---|
| `timezone` | `Asia/Kolkata` | Organisation timezone for "today" |
| `working_weekdays` | `[0,1,2,3,4]` | Mon–Fri |
| `pending_expiry_enabled` / `pending_expiry_hours` | `true` / `72` | Auto-release of unreviewed pending reservations |
| `requester_direct_cancel_pending` | `true` | Requesters can cancel their own pending requests without approval |
| `email_sender_name` / `email_sender_address` | — | From header |
| `admin_notification_recipients` | `[…]` | Recipients of new-request and change-request emails: ONE email addressed To all of them (everyone sees who else got it), not one email each |
| `email_cc_recipients` | `[]` | Up to 10 addresses copied (Cc) on **every** email Hackeduler sends, initiation email included. Skipped where that address is already the recipient. Applied when the email is sent, so queued emails pick up a change. The admin "Send test email" is not copied |
| `notify_requester_copy` | `true` | Copy the requester on POC emails |
| `smtp_host/port/username/starttls` | `null` (= env) | Non-secret SMTP overrides |

## 3. Email

- Backends: `smtp` (default), `console` (writes messages to the worker log), `memory` (tests).
- **Amazon SES (optional, alongside SMTP).** Admin -> Settings -> Email lets you pick the **primary** service (SMTP or SES), an
  optional **fallback** tried when the primary fails, the SES region and configuration set, and has **Send test email** buttons
  for each service. The delivery log shows which service sent each message. Prerequisites: the sender address (or domain) is a
  verified identity in SES in that region (and the account is out of the SES sandbox, or the recipients are verified), and
  permission to `ses:SendRawEmail`: with an IAM **role** on the server (e.g. EC2 instance role) nothing needs configuring (the
  container needs metadata hop limit 2); otherwise put an IAM user's keys in `.env` as `AWS_ACCESS_KEY_ID` and
  `AWS_SECRET_ACCESS_KEY` (never in the UI or database). Then `./deploy.sh` (or `docker compose up -d --build`) so the backend image gets the AWS library. The same
  settings can be preset with `HACKEDULER_EMAIL_PRIMARY`, `HACKEDULER_EMAIL_FALLBACK`, `HACKEDULER_AWS_REGION`.
- Use any SMTP relay or enterprise provider with SMTP submission (Microsoft 365 / Exchange, Google Workspace relay,
  SES SMTP, etc.): set `HACKEDULER_SMTP_HOST`, `HACKEDULER_SMTP_PORT`, `HACKEDULER_SMTP_STARTTLS=true` (or `HACKEDULER_SMTP_SSL=true`), plus the
  username and password.
- Delivery is asynchronous through the **worker**, which must be running. Admins can see delivery status, attempts
  and errors under **Admin → Email & Templates → Delivery log** and can requeue failures.
- For a provider that only offers an HTTP API (e.g. Graph sendMail), add a backend branch in
  `app/services/email_sender.deliver()`. Everything else (outbox, retry, logging) stays the same.

## 4. Background worker

New settings (Admin → Settings → Activity initiation email): `initiation_email_enabled` (default on) and
`initiation_email_days_before` (default 7). Per activity type, admins can override the number of days or switch the
email off, and edit the checklist of details it asks for. The wording is the editable template
`activity_initiation_poc` under Email & Templates. All emails to the POCs (approved, rejected, modified, cancelled, impacted, expired, change request declined, initiation) are ONE email addressed To every POC (not one email per POC). The initiation email is ONE email addressed To the POC(s) (plus the requester when the requester-copy setting applies), with the assigned engineer(s) in Cc (and the Settings Cc list after them). New-user and engineer emails use the templates `user_welcome`
(sent only for SSO-only accounts, with the sign-in URL from `public_base_url`) and `booking_confirmed_engineer`
(sent to each assigned engineer's email when a booking becomes approved).

### Email design: visual editor, logo and footer

**Admin → Email & Templates → Edit** opens a visual editor: format with buttons (bold, italic, heading, bullet list, link,
details table, button), click a variable chip to insert `{{Name}}` at the cursor, and see the real email in a live preview
that can be switched between **Desktop** and **Phone**. Pick one of three designs (Classic, Minimal, Banner) and a colour
(14 presets or any custom colour) per template.
The body editor also has **tables**: a label/value *Details table*, or a data table (choose rows and columns, add or remove rows and
columns, header row on/off) with banded rows. Variables work inside any cell, and the plain-text copy shows rows as `a | b | c`.

Every notification is sent as `text/plain` + `text/html` with the Hackeduler logo header (embedded in the message, so it shows
even when the client blocks remote images) and the footer ("Designed and developed by OffSec Team, InfoSec, IBS Group").
The HTML is responsive: on a phone the details table stacks and buttons go full width. Body HTML is cleaned on the server
(no scripts, images, event handlers or non-http(s) links) and placeholder values are escaped, so a name or comment can never
inject markup. Templates written in the older text style (`**bold**`, `- ` bullets) keep sending unchanged until they are opened
and saved in the visual editor, which converts them. Migrations `0017` and `0018` (new nullable/defaulted columns only) run
automatically on `./deploy.sh`.


`python -m app.worker` loops every `HACKEDULER_WORKER_INTERVAL_SECONDS` (default 30 s):

1. expires pending bookings past `expires_at` (releases locks, notifies the POC/requester, audits the change)
2. deactivates resources whose scheduled **inactive-from** date has arrived
3. (no longer marks bookings Completed: engineers and admins close them, see below)
4. queues the **Activity initiation** email for approved bookings whose send date (start date minus the configured days) has arrived; once per start date
5. delivers queued emails, with retry and backoff

`python -m app.worker --once` runs a single pass (suitable for cron). Admins can also trigger steps 1–3 with
`POST /api/admin/jobs/run`.

## 5. Conflict resolution workflow (admins)

Conflicts are opened automatically when:

| Trigger | Conflict type |
|---|---|
| A holiday is added or moved onto reserved working days | `holiday` |
| A holiday is removed or moved away from a booked span | `holiday` (schedule may now be shorter) |
| Leave is added or changed on a resource's reserved days | `leave` |
| Leave is cancelled or shortened inside a booked span | `leave` |
| A resource with bookings on or after its deactivation date is deactivated, immediately or from a date | `inactive_resource` |
| Force Allocate | `manual_override`, plus `overlapping_booking` for each overlapped booking |

The system never moves, cancels or reassigns a booking on its own. To resolve a conflict:

1. Open **Admin → Conflicts** (filter: Open), then open the booking from the conflict row.
2. Review the description, affected dates, the conflicting booking and POC details, and the audit history.
3. Choose an action on the booking's **Modify / Reassign** tab (each one is revalidated, audited, and emailed to
   the POC of an approved booking):
   - **Keep** (e.g. a backup engineer covers the leave day): no booking change.
   - **Recalculate** the duration against the new calendar (extends or shortens the end date).
   - **Reschedule** to a new start date.
   - **Reassign** to another resource.
   - **Cancel** the booking (with a reason).
   - If the only remaining option overlaps another booking, **Force Allocate** with a reason and explicit confirmation.
4. Coordinate with the POC if the dates changed.
5. Click **Resolve** and record the resolution note. Once all of a booking's conflicts are resolved, its
   `needs_review` flag clears. Resolved conflicts stay visible under the Resolved filter.

## 6. Backups and monitoring

- Back up PostgreSQL daily (`pg_dump -Fc`) and keep point-in-time WAL archives if possible. Test restores.
- Health endpoint: `GET /api/health` (checks DB connectivity).
- Monitor `email_notification_logs` for rows with `status='failed'`, open `booking_conflicts`, and worker logs.
- Logs never contain passwords, session tokens or SMTP credentials.

## 7. Single sign-on

SSO is built in and configured entirely under **Admin → Single Sign-On**. See [`SSO.md`](SSO.md) for step-by-step
provider set-up, role mapping and the break-glass procedure. Operationally:

- Set `HACKEDULER_ENCRYPTION_KEY` (a stable random value) and back it up with the database. It encrypts stored client
  secrets; if it changes, re-enter the client secrets.
- Set the **Public application URL** in the SSO screen (or `HACKEDULER_APP_BASE_URL`) to the HTTPS address users reach.
  Redirect URIs are built from it.
- The backend must be able to reach the IdP over HTTPS (discovery, JWKS, token endpoints). Allow outbound access
  through any egress proxy.
- **Break-glass:** if an SSO misconfiguration locks everyone out, set `HACKEDULER_FORCE_LOCAL_LOGIN=true`, restart the
  backend, sign in with a local admin password at `/login?local=1`, fix the configuration, then remove the variable.

## 8. Upgrading without losing data

**One command for every install and every upgrade:**

```bash
cd hackeduler
git pull            # or copy the new version's files over the old ones (keep .env and backups/)
./deploy.sh
```

`deploy.sh` never deletes data. Each run it:

1. Creates `.env` with random secrets on the very first install only. After that `.env` is yours and is kept.
2. Renames old `ORP_*` settings to `HACKEDULER_*` (the old file is saved as `.env.bak`).
3. Finds the database volume that holds your data, including the pre-rename `offsec-resource-planner_pgdata`, and
   refuses to start if a configured volume is missing instead of silently using an empty database.
4. **Backs up the database** to `backups/pre-deploy-<timestamp>.dump` before changing anything, and stops if the
   backup fails.
5. Rebuilds and restarts the containers. Database migrations run automatically, only add tables and columns, and
   run once each.
6. Waits until the app is healthy, and shows the logs if it isn't.

### Activity types: "Details to ask the POC for"

On **Admin → Activity Types → Edit** (with the Activity initiation email on) this field is a visual editor with the same
formatting as the template editor plus **tables** (choose rows and columns, add or remove rows and columns, header row on/off).
The content replaces `{{Required Details}}` in the Activity initiation email as a formatted block; a preview below the editor
shows it on Desktop and Phone, and the plain-text copy of the email shows tables as `Role | Accounts` lines. Leave the field empty
to use the built-in checklist. Values saved earlier in the old text style (`- ` bullets) keep working and are converted when
opened. No database change: the field already holds free text, and rich content is detected by its tags. The HTML is cleaned when
sent (no scripts, images, event handlers or non-http(s) links).

### Why data can't be lost

- **The database volume is external** (`external: true` in `docker-compose.yml`). Docker Compose never creates or
  deletes it, so `docker compose down`, `docker compose down -v`, rebuilds, folder renames and new checkouts all
  leave it alone. Only an explicit `docker volume rm <name>` removes it.
- **Automatic backups.** The `backup` service writes `backups/auto-<timestamp>.dump` every 24 hours and keeps 14
  days. Change this with `HACKEDULER_BACKUP_INTERVAL_HOURS` / `HACKEDULER_BACKUP_KEEP_DAYS`. Pre-deploy and manual
  backups are never pruned. Copy `backups/` to another machine or storage regularly.
- **Manual backup at any time:** `./scripts/backup-db.sh`.

Keep `HACKEDULER_SEED=none` (or `minimal`) on a system with real data. `demo` re-creates demo accounts you deleted.

### Restoring a backup

```bash
./scripts/restore-db.sh backups/hackeduler-YYYYMMDD-HHMMSS.dump   # asks for confirmation, replaces current data
```

New schema changes go in new Alembic revisions under `backend/alembic/versions/`. Never edit an existing one.

### Who is copied on "Booking modified"

The email says "Your security assessment booking has been updated by **<name of the person who made the change>**" (template variable `{{Modified By}}`). Assigned engineers can edit the details of their own approved bookings (Resource → My assignments → Edit details, reason required); administrators edit from Admin → Bookings. A real requester always gets a copy: in To through the "requester copy" setting, otherwise in Cc. A template you edited keeps its text; migration 0024 only replaces the original sentence where it is still present, so add `{{Modified By}}` yourself in Email & Templates if you removed it.

The Booking modified email is ONE message: To the POC(s) (and the requester copy, if enabled), with the assigned security engineer(s)
in Cc. When the resource is changed, the previous engineer is copied as well, so the person who loses the booking is told too.
The default template now includes `{{Engineer Names}}`; templates you already edited keep their text, so add the line in
Email & Templates if you want it shown. No database change.
If the POC list was changed, the people taken off it get the update in a second email, sent only to them (nobody gets it twice).

The engineers' "Booking confirmed" email (sent on approval) is also ONE email addressed To all assigned engineers; its greeting
reads "Hello Name1, Name2,".

### Admin screens: deep link to a booking

`/admin/bookings?booking=<booking id>` opens the Bookings page with that booking's details window already open (the address is
updated when a row is opened and cleared when the window is closed; other filters in the address are kept). In **Team Calendar**,
the application name and version in the day popup link there, so the booking can be opened in the same tab or, with Ctrl/Cmd-click,
a new tab. No backend or database change.

### Users page: counts and search

**Admin → Users** shows a summary strip at the top (users shown, by Role, by Sign-in — SSO / Password / SSO not yet signed in — and by
Status — Active / Disabled, plus Deleted when "Show deleted" is on) and a search box that matches any column in the table (name, email,
role, resource, products, implementation, sign-in, status, last login). Several words must all match. The counts follow the search.
Frontend only; no backend or database change.

### Yearly booking limit per activity type

**Admin → Activity types → Edit → "Bookings accepted per calendar year"** sets a maximum for that type (empty = unlimited, the default).
The year is the calendar year of the booking's start date (for a request with no date, the year it is approved). A booking uses the balance
once an admin **approves** it (approved or completed); pending, rejected, cancelled and expired requests do not. Example: limit 10 for 2027 means
the first requester sees "Balance for 2027: 10 of 10", and after one approval the next requester sees 9.

When the year is full, requesters cannot submit that type for that year and the booking form says so; an admin cannot approve another pending
request until the limit is raised (bookings created by an admin directly, e.g. Manual Allocation, still count but are never blocked).
Manual Allocation shows the same balance (for the year of the chosen date) when a limited activity is selected; if the year is full it
says so, but admins can still create the booking.
Requires migration 0019 (`./deploy.sh` runs it; it only adds a nullable column, existing data is untouched).

### Product and implementation tags

**Admin → Products → Edit** (on a product or an implementation) has a **Tags** field: type a tag and press Enter or comma; up to 20 tags
of 40 characters each. Tags are only for grouping, nothing else changes. The **Admin Dashboard** gets a **Tag** drop-down next to the
Product filter (shown once any tag exists); choosing a tag limits every KPI and chart to bookings whose product **or** implementation has
that tag (case-insensitive), and combines with the Product and date filters. The CSV/Excel download from the dashboard follows the tag too.
Requires migration 0020 (adds an empty tag list to both tables; existing data is untouched).

### My Bookings: PCI scope and search

**My Bookings** (requester) has a **PCI scope** column (a "PCI" badge when the booking is in PCI DSS scope, otherwise "Not in scope"; sortable)
and a search box that matches every column in the table (application, booking id, version, requested by, product, implementation, activity,
PCI, resource, dates, status, report, submitted). Several words must all match. Search runs in the browser on the loaded list, so it is
instant; the status tabs and "My bookings / product bookings" switch still filter on the server. The full booking id is shown on this page
and on the admin Bookings page. Frontend only.

### Team Calendar: Month and Week views

**Admin → Team Calendar** has a **Month | Week** switch and a **By day | By engineer** switch that works in both. Week, By day: seven
columns, every booking listed in full, no "+N more". Week, By engineer: one row per engineer, with Free / Leave per day. Month, By engineer:
one row per engineer and one narrow column per day, each booking a single bar across its days (weekends in between stay inside the bar;
scroll sideways, the engineer column stays put). Month, By day is the original calendar. The arrows move by a month or a week, and Today jumps back.
Engineer names are shown instead of "Resource 01…" (the resource name remains only as a fallback and in hover text); the filter is now
**Engineer**. Clicking a day opens the usual details pop-up, whose application name links to the booking. No database change.

### Several resources on one booking

**Manual Allocation** and **Modify booking** both have "Also block other resources for this booking". In Modify, current resources are pre-ticked, you can add or release resources and give an added resource its own start date and working days; busy resources are marked and nothing is saved if any is not free. The "Booking modified" email lists the resource changes, copies every engineer now on the booking and any engineer who was taken off it.

### Act as (admin on behalf of a user)

**Admin → Users → Act as** opens the app as that user (requester or resource) so an admin can do things on their behalf. An amber banner shows who you are acting as; **Exit act as** (or Sign out) returns to the admin session. Rules: other admins and disabled users cannot be acted as, passwords cannot be changed while acting, and the session ends after `HACKEDULER_ACT_AS_MINUTES` (default 60) or if the admin loses admin rights. Every action is stored as done by the user and carries the real admin in the audit log ("via admin …"). Emails still go to the real user.

### Team leads and the resource calendar

**Admin → Users → Add / Edit** shows a **Team lead** checkbox for users with the Resource role (it is cleared automatically if the role changes).
A lead gets an extra **Team Calendar** item in their menu: the same Month / Week and By day / By engineer calendar as the admin's, read-only
(every engineer's activity, leave and holidays; no links into admin pages). Turning the checkbox off removes access immediately, and nothing
else about the user changes. The Users page shows a "Lead" badge, a Leads count, and "lead" is searchable.

The resource user's own **dashboard calendar** now also has Month | Week and By day | By engineer (their own row: one bar per booking and leave).
Requires migration 0021 (adds `users.is_lead`, default false; existing users keep exactly the access they have).

### Informing the POC when a report is shared
Saving report details with **Report shared** ticked asks "Inform the POC?". **Yes** saves and sends ONE email (template "Penetration test report shared", subject `[Hackeduler] Penetration Test Report – {{Application Name}} | {{Booking ID}}`): To the POC(s) and the requester, Cc the *Admin notification recipients* (Admin → Settings) and the booking's engineers. **No** saves only; nothing is sent. The template is edited in Email & Templates like the others (variables `{{Report Link}}`, `{{Report Type}}`, `{{Report Comments}}`, `{{Modified By}}`); it appears automatically, no migration needed. The audit record notes whether the POC was notified.

### Editing a booking in any status
Administrators can edit every booking at any time (Bookings → open → Modify). Pending, approved and **completed** bookings can be edited in full (dates, activity, resources, details); a completed booking stays completed and every edit, in any status, sends the "Booking Updated" email. Rejected, cancelled and expired bookings hold no reservation, so only their details and product can be edited (the POC is emailed about that too). Every change needs a reason and is audited.

**Postponed after it was completed?** A booking is marked *Completed* by the engineer (or an admin) once its end date has passed. If you then move it to a date that has not passed, saving it **reopens** it as *Approved* (recorded in the status history and the audit log as `booking.reopened`), so the **Send / Resend initiation email** button comes back and the email goes out on schedule for the new date. A booking that was moved earlier but is still *Completed* with a future end date is reopened by opening **Modify**, entering a reason and saving (no other change is needed).

### Closing bookings, and the login reminders (engineers)
Bookings are **not** completed automatically any more. When an engineer logs in, a popup shows **today's activity** (reminder only), then, if any of their approved bookings have ended, a popup lists them with **Mark as completed** (per booking) and **Mark all as completed**. **Remind me later** hides it until the next login; a banner stays on every engineer page until the list is empty. An engineer can close only their own booking after its end date; an administrator can close any approved booking (booking → Mark completed). Closing is audited and sends no email.


## Appearance (style A/B, light/dark/system)

* Everyone can pick **Style A** (sidebar, indigo) or **Style B** (top bar, teal) and **Light**, **Dark** or **System** (follows the device).
  On the sign-in page the choice is kept in that browser; once signed in it is saved to the account (`users.ui_style`, `users.ui_mode`, migration 0026,
  both nullable) and follows the person to any device. The palette button in the header changes it and has "Use default".
* Admin > Settings > Appearance sets the **default** (`ui_default_style`, `ui_default_mode`) for people who have not chosen. The default is A / System.
* Migration 0026 only adds the two nullable columns; no existing data changes and every existing user starts on the default look.

## Suitable to scan
Approving a booking now asks the admin Yes/No (required). Manual allocation has a "Suitable to scan" tick box (unticked = No). The value shows in the admin Bookings list (with a filter), the booking detail and the exports, and can be changed from Modify. Migration 0027 adds the nullable column; existing bookings stay "Not decided". Run `./deploy.sh` to apply it.

## My Bookings: bookings where I am the POC
The requester's My Bookings tab lists bookings they made and bookings that name their login email in the POC list. A "My role" column shows Requester or POC. A POC can request cancel/reschedule like the requester. No migration; nothing is emailed differently.

## My Bookings shows the engineer's name
Outside pending, the requester's My Bookings table and detail show the engineer's name instead of "Resource NN". Cancelled, rejected and expired bookings keep the name and dates in grey. Calendars and the booking form stay anonymous. No migration.

## Login page: Microsoft first, password as a hidden backup
When an SSO provider is enabled, the login page shows only the large SSO button (plus the Style/Mode controls). Email and password sign-in is behind the small "Trouble signing in? Use email & password" link (or "Administrator password sign-in" when password login is limited to admins), and `/login?local=1` opens it directly (bookmark this as the break-glass link). With no SSO provider the password form shows straight away. The "Local login" policy in Settings is unchanged.

## Spark report feed (Admin > Integrations)
Spark posts each approved report (booking id, "Met Report"/"Not Met Report", SharePoint link) to Hackeduler. Setup: Admin > Integrations > Spark: generate the API key (shown once; give it to the Spark team), set "Address Spark calls" (internal address when Spark is on the same server/network, public URL otherwise), optionally restrict by IP, then switch the feed on. It is OFF by default. Migration 0028 adds the `booking_reports` history table (existing manual reports are copied in as the first entry) and the `spark_integration` settings row; nothing on existing bookings changes. Manual report entry still works and joins the same history. Rotating the key stops the old key at once. Spark may retry safely: a repeat of the current report is ignored without an email.

## Application version
The version (V1.0.0(1)) is shown in About Hackeduler, the sidebar About link and the login page footer. It is written `V<version>(<build>)`, e.g. V1.0.0(1). To release a new version change `"version"` and `"appBuild"` (the build number) in `frontend/package.json` (the screens follow it) and `version=` in `backend/app/main.py` (API docs page), then run `./deploy.sh`.

## Engineer pending actions (admin)
Admins have a button beside the theme menu (tick icon, red count) that opens one popup of everything engineers still have to do: approved bookings whose end date has passed (**Mark complete**) and completed bookings with no report shared (**Share report**), grouped per engineer, with an *Open booking* link. It is view-only; engineers still complete bookings and share reports themselves.

Booking rows in Admin Bookings, My Bookings and My Assignments carry a very light tint of the status colour.

## Security headers, allowed host names, comment characters
- **HSTS and CSP.** Every response over HTTPS carries `Strict-Transport-Security: max-age=31536000; includeSubDomains`. The web container sends one Content-Security-Policy (`default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'`: no inline scripts or styles, no `unsafe-*` keyword, no `eval`, `data:` URLs or wildcards); the API sends its own stricter one. The email and activity-type previews are drawn in an isolated shadow root (no iframe) and apply the email's styles through the browser's style object model, so they need no inline-style allowance.
- **Host header allow-list.** The app answers only to its own names: the DNS name, this server's host name and IP addresses, `localhost`, plus anything in `HACKEDULER_EXTRA_HOSTS`. `./deploy.sh` works the list out on every run and prints `Allowed host names: ...`. Any other `Host` gets `400 Invalid host header`. `X-Forwarded-Host` is dropped at the HTTPS front and the web container and never used. Reaching the app through a load balancer or DNS alias that is not listed gives 400: run `./deploy.sh --allowed-hosts name1,10.0.0.5` (keeps working on later deploys). `--allowed-hosts '*'` switches the check off (break-glass).
- **Comments.** `<` and `>` are not accepted in any text field (except passwords, secrets and the rich-text e-mail/activity editors): the input boxes ignore them and the API answers 422 `Fields cannot contain the < or > characters.` Text already stored is not changed.

## Spark marks bookings completed
Admin → Integrations → **Spark – mark bookings completed** (off by default; needs the Spark API key). Spark calls `POST /api/integrations/spark/bookings/status` with the booking id and `"Completed"` when a job reaches *Ready for Review*. Only approved bookings are completed. Migration 0029 adds the switch; run `./deploy.sh`.

## Deleting and restoring bookings (admin only)
Admin → Bookings → open a booking → **Delete booking** (reason + type `DELETE`). It is a soft delete: hidden from everyone, resource days freed, no email, kept in the database and the audit log. Tick **Show deleted bookings** to see them (greyed); open one and press **Restore booking** to bring it back (refused if its days were booked again meanwhile). Migration 0030 adds three empty columns; existing bookings are untouched. To erase rows physically (test data) use `scripts/delete-test-bookings.sql`.

## Removing items from "Engineer pending actions"
In the admin **Engineer pending actions** popup each row has a **Remove** button for bookings that need no action (tests, project work). The item then never shows again in that popup or in any engineer's pending list / login reminder. The booking is not deleted or changed. To bring it back: Admin → Bookings → open the booking → **Show in pending lists again**. Migration 0031 adds three empty columns; run `./deploy.sh`.

## Days planned vs utilised
Completing a booking records, automatically, the working days from its start to the completion day for each engineer (own calendar and leave). A **Days** column shows "Planned n · Utilised m" in Admin Bookings, My Bookings and My Assignments; the admin booking details show the work period per engineer; the dashboard's **Monthly resource utilisation (%)** counts utilised days for completed bookings (planned days for the rest). Completing a booking late therefore counts the late days: Spark's *Ready for Review* call is the exact signal. Bookings completed before V1.0.0(9) are not recalculated. Migration 0032 adds the `booking_utilization` table; run `./deploy.sh`.

## Booking comment in the booking tables
The comment the requester typed when making a booking now shows in small gray text directly under the **Version** in the booking tables of all three roles (Admin Bookings, requester My Bookings, engineer My Assignments): the first two lines, with the full text on hover. Bookings without a comment look as before. Display only; no migration and no API change.

## Utilisation: planned vs actual, and admin completion
- **Monthly resource utilisation** is now a grouped bar chart per month: **Planned** (days booked) next to **Actual** (days really worked on completed bookings); the Table button shows Month, Planned days, Actual days, Capacity days and Utilisation %.
- **Utilisation % = Actual days / Capacity days** (monthly chart and the top **Utilisation** card). Planned days are shown separately and no longer mixed in. A month looks low until its bookings are marked completed; the current month is drawn lighter. The *Resource-wise allocation* chart still shows booked days.
- **Admin can complete any approved booking** (including ones with an engineer) from the booking details, with the **Mark completed** button, when the engineer forgot. Days utilised are worked out automatically as for any completion. API: `POST /api/admin/bookings/{id}/complete` (already existed; only the button was hidden for bookings with an engineer). No migration.

## New booking: POC defaults to the requester
On the requester's **New booking** form, **POC name** and **POC email** are filled with the logged-in user's full name and login email. Both stay editable (several comma-separated emails as before). A field the requester has typed in or cleared is never refilled; an account without a full name gets only the email filled. Frontend only: no API, database or migration change, and existing bookings are untouched.

## Hackie, the chat assistant (read-only)
**Admin → Integrations → "Hackie – chat assistant"** switches the chat on for everyone (**off by default**: nothing changes for users until you switch it on). When on, a chat button appears bottom-right for requesters, engineers and admins.

- **What it answers (from the application's own database, read-only):** booking status, dates, engineers (never before approval), POC, days planned/utilised, report state and comments, pending approvals and pending work, reports not shared, holidays, an engineer's own leave; for admins also engineers' availability and leave, counts and utilisation (actual ÷ capacity).
- **Who sees what:** every question runs as the signed-in person through fixed, read-only lookups, so Hackie shows exactly what their own screens show: a requester their own bookings (and ones naming them as POC), an engineer their approved/completed assignments and leave, an admin everything the admin screens show. It cannot create, change or delete anything, has no free database access and never touches passwords, keys or tokens.
- **Audit:** every question is logged (`assistant.ask`, or `assistant.ask_ai` when an AI model answered) with the question text, the lookups used and the mode; the answer text is not stored.
- **Two modes.** *Rules* (default): keywords and dates are understood by the application itself; nothing leaves the server. *AI model* (optional, **Hackie – AI model** card): an AI model understands free-form questions and chooses among the same lookups. Providers: **Claude (Anthropic API)**, or **any OpenAI-compatible server** (for example one inside your network; the address must include the version path, e.g. `http://llm.internal:8000/v1`). Enter model name and API key (stored **encrypted**, never shown again; rotating `HACKEDULER_ENCRYPTION_KEY` means entering it again), then **Save AI settings** and **Test connection**. A per-person daily limit and a timeout protect cost and speed. If the AI service fails or the limit is reached, Hackie automatically answers from the rules and says so.
- **Network and privacy:** with a cloud provider, each question and the booking details it looks up are sent to that provider, and the server must be able to reach its address (allow outbound HTTPS, or set `HTTPS_PROXY` for the backend). Link-local/cloud-metadata addresses are refused as the AI address.
- **Deploy:** run `./deploy.sh` (migration 0033 adds the one-row `assistant_settings` table; existing data is untouched).

## Modifying a booking: notify or not
In **Admin → Bookings → Modify / Reassign**, Save asks *Notify about this change?* (only when something other than the internal scan decision changed). **Yes** saves and sends the usual "Booking Updated" email; **No** saves without any email (also to the previous engineer/POC); **Cancel update** saves nothing and returns to the form. The form's **Cancel** button discards the edits and returns to Overview. The audit log records `booking.modified_email` or `booking.modified_no_email`.

## Engineer: pending actions and ID search
Engineers get the same clipboard button as admins in the header: **My pending actions** (bookings to mark complete, reports to share), own items only, **no Remove** button (only admins hide items). **My assignments** search also finds a booking by its ID or the first characters of it.

## Engineer: completing early
In **My assignments → open an approved booking**, **Mark completed early** (end date still ahead) asks for a mandatory comment explaining why; after the end date the button is **Mark completed** and the comment is optional. The comment appears in the booking's Audit tab for admins. Actual days used are counted up to the completion day (fewer than planned); the remaining planned days stay reserved, as with an admin's early completion.

## Team Calendar: scans that need no resource
The day pop-up has a separate **Scans without a resource** section (XBOW etc.), the grid shows a purple chip on those days, and the **Engineer** filter has **⚙ XBOW scans (no resource)** to show only them. They do not count as booked days and do not change who is free.

## Tabs, sorting and "Concluded – not completed"
- **My assignments** (engineer) has two tabs, *Upcoming / In progress* and *Completed*, sorted by dates (earliest first). **My Bookings** (requester) has *Upcoming / In progress* (pending, approved, concluded), *Completed* and *Cancelled / Rejected / Expired*. Engineers never see cancelled bookings.
- **Concluded, not completed:** the engineer finished their part but the booking is not complete. Mandatory comment; the status stays Approved and shows an orange badge; admins and the requester see the comment. The booking is completed later with *Mark completed* (engineer or admin). Migration **0034** adds three nullable columns to `bookings` (no existing data changes); `./deploy.sh` applies it.

**Admin → Bookings** has the same three tabs as the requester (*Upcoming / In progress*, *Completed*, *Cancelled / Rejected / Expired*, with counts), opens sorted by dates (earliest first), shows the *Concluded – not completed* badge and comment, and offers a **Concluded, not completed** button (comment required) next to *Mark completed*. Links such as `?status=completed` open the matching tab.

**Admin → Bookings layout:** download buttons and the search criteria (all statuses in the Status filter) are common to every tab; the tabs sit after the criteria, directly above the table, and show how many bookings match the criteria in each. Choosing a status jumps to its tab.

## Send email to POCs (admin Bookings)
- Tick bookings (the selection is kept across tabs and pages, max 50) and press **Send email (N)**. Each booking gets its own email to its POC; the admin notification recipients (Settings) are always in Cc. Choose Low (default), Medium or High importance; Medium/High add an importance tag at the top, High also sets the mail priority headers.
- The wording frame (greeting, signature) is the template **Admin message (to POC)** in Admin → Email templates. Migration **0035** adds one nullable `importance` column to `email_notification_logs`; `./deploy.sh` applies it. No existing data changes.
