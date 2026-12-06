-- Delete test bookings and everything that belongs to them:
--   (1) bookings whose application name starts with "aray" (any capitals), and
--   (2) bookings SUBMITTED from 05 Dec 2026 to 06 Dec 2026 (India time, inclusive).
-- Removed with each booking: its reports (Spark + manual), extra resources, conflicts, reservation locks,
-- change requests, email log lines and status history. Users, products, resources, settings, the Spark key and
-- the AUDIT LOG are NOT touched (the audit log is append-only by design and keeps the trail).
--
-- 1. Take a backup first:   ./scripts/backup-db.sh
-- 2. Preview (changes nothing, ends with ROLLBACK):
--      docker compose exec -T db psql -U "${POSTGRES_USER:-hackeduler}" -d "${POSTGRES_DB:-hackeduler}" -f - < scripts/delete-test-bookings.sql
-- 3. If the preview lists exactly the bookings you want gone, change the last line from ROLLBACK; to COMMIT; and run it again.
-- To change what is selected, edit the three values in the "cfg" line below.

\set ON_ERROR_STOP on
BEGIN;

CREATE TEMP TABLE cfg AS
SELECT 'aray%'::text                                AS name_like,   -- application name starts with this (case-insensitive)
       timestamptz '2026-12-05 00:00 Asia/Kolkata'  AS from_ts,     -- submitted on or after
       timestamptz '2026-12-07 00:00 Asia/Kolkata'  AS to_ts;       -- ... and before (i.e. up to the end of 06 Dec)

CREATE TEMP TABLE doomed AS
SELECT b.id,
       CASE WHEN b.application_name ILIKE c.name_like THEN 'name' ELSE 'date' END AS why
FROM bookings b, cfg c
WHERE b.application_name ILIKE c.name_like
   OR (b.submitted_at >= c.from_ts AND b.submitted_at < c.to_ts);

-- PREVIEW 1: the bookings that will be deleted
SELECT d.why AS matched_by, b.id, b.application_name, b.status,
       to_char(b.submitted_at AT TIME ZONE 'Asia/Kolkata', 'DD Mon YYYY HH24:MI') AS submitted_ist,
       u.email AS requester
FROM doomed d JOIN bookings b ON b.id = d.id LEFT JOIN users u ON u.id = b.requester_id
ORDER BY b.submitted_at;

-- PREVIEW 2: how many rows go, per table
SELECT 'bookings' AS tbl, count(*) FROM doomed
UNION ALL SELECT 'booking_reports',         count(*) FROM booking_reports         WHERE booking_id IN (SELECT id FROM doomed)
UNION ALL SELECT 'booking_extra_resources', count(*) FROM booking_extra_resources WHERE booking_id IN (SELECT id FROM doomed)
UNION ALL SELECT 'booking_conflicts',       count(*) FROM booking_conflicts       WHERE booking_id IN (SELECT id FROM doomed) OR conflicting_booking_id IN (SELECT id FROM doomed)
UNION ALL SELECT 'booking_resource_locks',  count(*) FROM booking_resource_locks  WHERE booking_id IN (SELECT id FROM doomed)
UNION ALL SELECT 'booking_change_requests', count(*) FROM booking_change_requests WHERE booking_id IN (SELECT id FROM doomed)
UNION ALL SELECT 'email_notification_logs', count(*) FROM email_notification_logs WHERE booking_id IN (SELECT id FROM doomed)
UNION ALL SELECT 'booking_status_history',  count(*) FROM booking_status_history  WHERE booking_id IN (SELECT id FROM doomed);

-- DELETE (children first)
DELETE FROM booking_reports         WHERE booking_id IN (SELECT id FROM doomed);
DELETE FROM booking_extra_resources WHERE booking_id IN (SELECT id FROM doomed);
DELETE FROM booking_conflicts       WHERE booking_id IN (SELECT id FROM doomed) OR conflicting_booking_id IN (SELECT id FROM doomed);
DELETE FROM booking_resource_locks  WHERE booking_id IN (SELECT id FROM doomed);
DELETE FROM booking_change_requests WHERE booking_id IN (SELECT id FROM doomed);
DELETE FROM email_notification_logs WHERE booking_id IN (SELECT id FROM doomed);
-- the status history is append-only (a trigger blocks deletes): lift it for this one statement, inside this transaction
ALTER TABLE booking_status_history DISABLE TRIGGER trg_status_history_immutable;
DELETE FROM booking_status_history  WHERE booking_id IN (SELECT id FROM doomed);
ALTER TABLE booking_status_history ENABLE TRIGGER trg_status_history_immutable;
DELETE FROM bookings                WHERE id IN (SELECT id FROM doomed);

-- RESULT: bookings left, and proof the append-only trigger is back on ('O' = enabled)
SELECT (SELECT count(*) FROM bookings) AS bookings_left,
       (SELECT tgenabled FROM pg_trigger WHERE tgname = 'trg_status_history_immutable') AS history_trigger;

ROLLBACK;   -- <-- change to COMMIT; once the preview is right
