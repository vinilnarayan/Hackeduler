-- Set "Suitable to scan" = No for every booking still "Not decided",
-- EXCEPT bookings whose product is iCargo (those stay "Not decided").
-- Bookings already marked Yes or No are never touched.
--
-- Run (from the hackeduler/ folder, against Amazon RDS):  ./scripts/run-sql.sh scripts/set-scan-no-except-icargo.sql
-- It runs in one transaction. Review the PREVIEW, then change ROLLBACK to COMMIT at the bottom.
-- Take a backup first:  ./scripts/backup-db.sh

BEGIN;

-- PREVIEW: what would change, by product (NULL product = booking with no product)
SELECT COALESCE(p.name, '(no product)') AS product, count(*) AS will_become_no
FROM bookings b LEFT JOIN products p ON p.id = b.product_id
WHERE b.suitable_to_scan IS NULL
  AND COALESCE(lower(trim(p.name)), '') <> 'icargo'
GROUP BY 1 ORDER BY 1;

UPDATE bookings b
SET suitable_to_scan = FALSE
WHERE b.suitable_to_scan IS NULL
  AND NOT EXISTS (SELECT 1 FROM products p
                  WHERE p.id = b.product_id AND lower(trim(p.name)) = 'icargo');

-- RESULT: overall state counts after the update
SELECT CASE suitable_to_scan WHEN TRUE THEN 'Yes' WHEN FALSE THEN 'No' ELSE 'Not decided' END AS state, count(*)
FROM bookings GROUP BY 1 ORDER BY 1;

ROLLBACK;   -- <-- change to COMMIT; once the numbers look right
